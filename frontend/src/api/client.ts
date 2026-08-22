import axios from 'axios'

export interface TaskResult {
  task_id: string
  status: string
  message?: string | null
  images: string[]
}

export interface GenerateParams {
  product_desc: string
  requirement: string
  style: string
  count: number
}

export const STYLES = [
  '电商白底图',
  '咖啡馆场景',
  '户外自然光',
  '极简高级感',
  '节日促销海报',
]

export async function generate(file: File, params: GenerateParams) {
  const form = new FormData()
  form.append('file', file)
  form.append('product_desc', params.product_desc)
  form.append('requirement', params.requirement)
  form.append('style', params.style)
  form.append('count', String(params.count))
  const { data } = await axios.post<{ task_id: string }>('/api/generate', form)
  return data
}

export async function getTask(taskId: string) {
  const { data } = await axios.get<TaskResult>(`/api/tasks/${taskId}`)
  return data
}

export async function listTasks(limit = 10) {
  const { data } = await axios.get<TaskResult[]>('/api/tasks', { params: { limit } })
  return data
}

export async function changeBg(file: File, params: { scene: string; style: string; count: number }) {
  const form = new FormData()
  form.append('file', file)
  form.append('scene', params.scene)
  form.append('style', params.style)
  form.append('count', String(params.count))
  const { data } = await axios.post<{ task_id: string }>('/api/change-bg', form)
  return data
}

export async function asr(file: Blob, fmt = 'wav') {
  const form = new FormData()
  form.append('file', file, fmt === 'opus' ? 'voice.webm' : `voice.${fmt}`)
  form.append('fmt', fmt)
  const { data } = await axios.post<{ text: string; duration: number }>('/api/asr', form)
  return data
}

export async function describeProduct(file: File) {
  const form = new FormData()
  form.append('file', file)
  const { data } = await axios.post<{ description: string }>('/api/describe', form)
  return data
}

export interface MemoryItem {
  id: number
  kind: string
  content: string
  source_session: string
  created_at: string
  updated_at: string
  last_used_at: string
}

export interface ChatResult {
  session_id: string
  reply: string
  images: string[]
  reviews?: ReviewItem[]
  memorized?: MemoryItem[]
}

export async function chat(message: string, sessionId: string, file?: File) {
  const form = new FormData()
  form.append('message', message)
  if (sessionId) form.append('session_id', sessionId)
  if (file) form.append('file', file)
  const { data } = await axios.post<ChatResult>('/api/chat', form)
  return data
}

export interface ReviewItem {
  pass: boolean
  reason: string
}

export interface ChatMsg {
  role: 'user' | 'agent'
  text: string
  images: string[]
  reviews?: ReviewItem[]
  memorized?: MemoryItem[]
}

export interface SessionMeta {
  session_id: string
  title: string
  snippet: string
  updated_at: string
  image_count: number
}

export interface SessionMessage {
  role: 'user' | 'assistant'
  content: string
  images: string[]
  reviews?: ReviewItem[]
}

export interface SessionDetail {
  session_id: string
  messages: SessionMessage[]
  images: string[]
  product_uploaded: boolean
}

export async function listSessions(limit = 50) {
  const { data } = await axios.get<SessionMeta[]>('/api/sessions', { params: { limit } })
  return data
}

export async function getSession(sessionId: string) {
  const { data } = await axios.get<SessionDetail>(`/api/sessions/${sessionId}`)
  return data
}

export async function deleteSession(sessionId: string) {
  const { data } = await axios.delete<{ ok: boolean }>(`/api/sessions/${sessionId}`)
  return data
}

export async function regenerate(sessionId: string) {
  const form = new FormData()
  form.append('session_id', sessionId)
  const { data } = await axios.post<ChatResult>('/api/regenerate', form)
  return data
}

export interface ImageItem {
  url: string
  name: string
  mtime: string
}

export interface KbDoc {
  doc_id: string
  name: string
  doc_type: string
  status: string
  chunk_count: number
  user_id: string
  created_at: string
  library_id: string
  library_name: string
}

export interface KbLib {
  lib_id: string
  name: string
  description: string
  created_at: string
  doc_count: number
}

export interface KbHit {
  content: string
  doc_id: string
  doc_name: string
  score: number
  library: string
}

export interface KbSearchResult {
  matched: boolean
  hits: KbHit[]
  threshold: number
  library: string
  message: string
}

export async function kbUpload(file: File, libraryId?: string) {
  const form = new FormData()
  form.append('file', file)
  if (libraryId) form.append('library_id', libraryId)
  const { data } = await axios.post<{ doc_id: string; name: string; chunk_count: number }>('/api/kb/upload', form)
  return data
}

export async function listKbDocuments() {
  const { data } = await axios.get<KbDoc[]>('/api/kb/documents')
  return data
}

export async function kbSearch(query: string, topK = 5, threshold?: number, library?: string) {
  const form = new FormData()
  form.append('query', query)
  form.append('top_k', String(topK))
  if (threshold !== undefined) form.append('threshold', String(threshold))
  if (library) form.append('library', library)
  const { data } = await axios.post<KbSearchResult>('/api/kb/search', form)
  return data
}

export async function kbDelete(docId: string) {
  const { data } = await axios.delete<{ ok: boolean }>(`/api/kb/${docId}`)
  return data
}

export async function listKbLibraries() {
  const { data } = await axios.get<KbLib[]>('/api/kb/libraries')
  return data
}

export async function createKbLibrary(name: string, description = '') {
  const form = new FormData()
  form.append('name', name)
  if (description) form.append('description', description)
  const { data } = await axios.post<{ lib_id: string; name: string; description: string }>('/api/kb/libraries', form)
  return data
}

export async function deleteKbLibrary(libId: string) {
  const { data } = await axios.delete<{ ok: boolean }>(`/api/kb/libraries/${libId}`)
  return data
}

export async function listMemories() {
  const { data } = await axios.get<MemoryItem[]>('/api/memory')
  return data
}

export async function addMemory(content: string, kind = '习惯') {
  const form = new FormData()
  form.append('content', content)
  form.append('kind', kind)
  const { data } = await axios.post<MemoryItem>('/api/memory', form)
  return data
}

export async function deleteMemory(id: number) {
  const { data } = await axios.delete<{ ok: boolean }>(`/api/memory/${id}`)
  return data
}

export async function listImages() {
  const { data } = await axios.get<ImageItem[]>('/api/images')
  return data
}

