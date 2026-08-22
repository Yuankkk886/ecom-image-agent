/**
 * 浏览器录音 → webm/opus Blob（MediaRecorder 方案，稳定可靠）。
 *
 * 为什么不用 ScriptProcessor：
 *   1) 输入声道数传 0 会完全没有输入声道（Web Audio 规范），采不到任何音频；
 *   2) ScriptProcessor 已被废弃，在真实浏览器上触发不稳定。
 * 改用 MediaRecorder（一等公民 API），输出 audio/webm;codecs=opus，
 * 百炼 qwen-audio-3.0-asr-flash 的 format=opus 可直接识别，无需转码。
 *
 * 用法：
 *   const r = new AudioRecorder()
 *   r.onTick = (sec) => { ... }
 *   await r.start(60)          // 开始录音，60s 自动停止
 *   const blob = await r.stop() // 结束，返回 webm/opus Blob（也可 cancel() 丢弃）
 */
export class AudioRecorder {
  private mediaRecorder: MediaRecorder | null = null
  private stream: MediaStream | null = null
  private chunks: Blob[] = []
  private startTs = 0
  private maxSeconds = 60
  private timer: number | null = null
  onTick: ((seconds: number) => void) | null = null
  onAutoStop: (() => void) | null = null

  async start(maxSeconds = 60): Promise<void> {
    this.maxSeconds = maxSeconds
    this.chunks = []
    if (typeof MediaRecorder === 'undefined') {
      throw new Error('当前浏览器不支持录音（MediaRecorder），请使用 Chrome / Edge')
    }
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true })

    const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus']
    let mime = ''
    for (const c of candidates) {
      if (MediaRecorder.isTypeSupported(c)) { mime = c; break }
    }
    this.mediaRecorder = mime
      ? new MediaRecorder(this.stream, { mimeType: mime })
      : new MediaRecorder(this.stream)

    this.mediaRecorder.ondataavailable = (e) => {
      if (e.data && e.data.size) this.chunks.push(e.data)
    }
    // 每 1s 产出一个小片段，stop 时最后一小段也会通过 dataavailable 送达
    this.mediaRecorder.start(1000)
    this.startTs = Date.now()
    this.timer = window.setInterval(() => {
      const sec = (Date.now() - this.startTs) / 1000
      this.onTick?.(sec)
      if (sec >= this.maxSeconds) {
        this.onAutoStop?.()
      }
    }, 250)
  }

  get seconds(): number {
    return this.startTs ? (Date.now() - this.startTs) / 1000 : 0
  }

  /** 结束录音并返回 webm/opus Blob */
  async stop(): Promise<Blob> {
    if (this.timer !== null) { window.clearInterval(this.timer); this.timer = null }
    const mr = this.mediaRecorder
    if (!mr) throw new Error('录音器未初始化')
    if (mr.state !== 'inactive') {
      const stopped = new Promise<void>((res) => { mr.onstop = () => res() })
      mr.stop()
      await stopped
    }
    const blob = new Blob(this.chunks, { type: mr.mimeType || 'audio/webm' })
    this.cleanup()
    if (blob.size < 300) {
      throw new Error('没有采集到声音（麦克风可能被静音或未工作），请重试')
    }
    return blob
  }

  /** 丢弃本次录音 */
  cancel(): void {
    if (this.timer !== null) { window.clearInterval(this.timer); this.timer = null }
    try {
      if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') this.mediaRecorder.stop()
    } catch { /* noop */ }
    this.cleanup()
  }

  private cleanup(): void {
    this.stream?.getTracks().forEach((t) => t.stop())
    this.mediaRecorder = null
    this.stream = null
    this.chunks = []
  }
}
