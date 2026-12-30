# 电商生图 Agent（Ecom Image Agent）

> 状态：**功能基本完成，可本地使用**。L2 多模态 Agent：对话式生成电商商品营销图，支持保留商品换背景、文生图、视觉识别、会话持久化、半自动审图重试。

## 功能一览

- 💬 **L2 Agent 对话**：多轮对话 + 意图理解 + 工具调用（OpenAI 兼容 function calling），自动选择生图 / 换背景 / 识别商品
- 🧩 **多模型可选**：内置 DeepSeek、OpenAI、通义千问、Kimi、智谱 GLM、SiliconFlow，支持自定义 OpenAI 兼容接口；每个供应商可配置多个模型，前端切换后按会话请求路由
- 🎨 **商品一致性优先**：当前会话已有商品原图时强制走图像编辑链路（`IMAGE_EDIT_MODEL`，当前默认 `qwen-image-2.0`），禁止降级到文生图；仅替换背景，严格锁定商品主体
- 🖼 **文生图**：按需求生成全新图片（qwen-image-2.0 / wan 系列）
- 👁 **视觉识别与审图分离**：商品识别和审图优先用 `qwen3-vl-plus`，并支持通过 `VISION_REVIEW_MODEL` 配置独立审图模型
- 📚 **知识库（RAG，多库）**：商品库/品牌视觉规范库/活动库（负责人可自建）；Agent 按问题类型自动选库检索（相关度 ≥ 阈值才注入，默认 0.6 可配置）；指定库/全库未命中统一处理——不编造，按用户图+描述生成，缺图缺描述则请用户提供
- 🧠 **记忆管理（跨会话偏好 + 情景反馈）**：对话后自动抽取偏好与反馈（风格/场景/品牌/习惯/反馈），embedding 去重合并、按当前消息向量检索注入；手动添加/删除（遗忘）、上限淘汰；长对话自动摘要压缩；事件账本（L1）可回放审计
- 🎤 **语音输入（多模态）**：点 🎤 口述需求，浏览器 MediaRecorder 录音（webm/opus）→ 阿里云百炼 qwen-audio-3.0-asr-flash 转写，识别结果回填输入框可编辑后发送
- 🔁 **严格商品审图**：有原图时按轮廓、比例、部件数量、颜色、材质、Logo/文字逐项比对；解析失败也按不通过处理，未通过会标注原因并可手动"重新生成"
- 💾 **会话持久化**：SQLite 落盘，后端重启 / 前端刷新不丢对话
- ⚙️ **企业级存储**：Redis 会话/任务（Redis 不可用时自动回退 SQLite，旧会话自动迁移）
- 🗑 **删除对话**：删除会话及其关联的商品图、生成图片
- 🎛 **Codex 风格界面**：侧边栏折叠、会话按今天/昨天/更早分组、主题色自定义、聊天记录显示最新生成图缩略图 + 画廊按日期（今天/昨天/日期）分组

## 架构

```mermaid
flowchart LR
    U["用户：对话 / 上传商品图"] --> FE["前端 Vue3（Codex 风格：侧边栏 + 对话流 + 输入区）"]
    FE --> BE["后端 FastAPI"]
    BE --> AG["Agent 编排（agent/agent.py）"]
    AG --> LLM["多模型 LLM：DeepSeek / OpenAI / 通义千问 / Kimi / 智谱 / 自定义兼容接口"]
    AG --> T1["工具：文生图（image_gen）"]
    AG --> T2["工具：换背景（inpaint + IMAGE_EDIT_MODEL）"]
    AG --> T3["工具：识别商品（qwen3-vl）"]
    FE --> ASR["语音输入：录音 → qwen-audio-3.0-asr-flash 转写"]
    T1 --> RV["审图（review：qwen3-vl-plus 优先 / flash 回退）"]
    T2 --> RV
    RV --> RES["结果图片 + 质检标注"]
    RES --> FE
    BE --> DB[("会话/任务存储：Redis 优先 / SQLite 兜底")]
```

## 目录结构

```
ecom-image-agent/
├── README.md
├── requirements.txt / .env.example / .gitignore
├── start_backend.bat / start_frontend.bat   # 一键启动
├── backend/
│   └── app/
│       ├── main.py            # FastAPI 入口
│       ├── config.py          # 配置（从 .env 读取）
│       ├── schemas.py         # 接口数据结构
│       ├── storage.py         # 上传/输出文件读写
│       ├── db.py              # SQLite 会话持久化 + 列表/删除
│       ├── store.py           # 统一存储：Redis 优先 / SQLite 兜底（含旧数据迁移）
│       ├── api/routes.py      # HTTP 接口
│       ├── agent/
│       │   ├── agent.py       # ★ L2 Agent：工具注册表 + function calling + 会话
│       │   └── orchestrator.py# 快捷模式任务编排（接口保留备用）
│       └── services/
│           ├── llm.py         # 多供应商 OpenAI 兼容对话 + qwen3-vl 视觉
│           ├── model_registry.py # 多模型目录、可用性检测与路由解析
│           ├── image_gen.py   # 生图（qwen-image / wan 自动选接口）
│           ├── inpaint.py     # 换背景（IMAGE_EDIT_MODEL，当前 qwen-image-2.0）
│           ├── review.py      # 商品一致性严格审图（强模型优先 + flash 回退）
│       │   └── kb.py          # 知识库（RAG）：切分/向量化/检索（阈值 0.8）
│       │   ├── memory.py      # 长期记忆：抽取/去重/注入/遗忘 + 长对话摘要 + 向量检索
│       │   └── ledger.py      # 事件账本（L1）：只追加流水，审计回放
│           └── bg_removal.py  # 抠图（rembg，可选）
└── frontend/
    └── src/
        ├── App.vue            # 外壳：侧边栏 + 顶栏 + 视图切换
        ├── components/
        │   ├── Sidebar.vue    # 可折叠侧边栏（分组/主题色/删除）
        │   └── UploadBox.vue
        ├── views/
        │   ├── ChatView.vue   # ★ 对话主界面（文字 + 生成图缩略图 + 质检状态行）
        │   └── GalleryView.vue# 结果画廊
        ├── KnowledgeView.vue# 知识库（上传/文档/检索测试）
        ├── MemoryView.vue   # 记忆管理（列表/删除/手动添加）
        └── api/client.ts      # 后端接口封装
```

## 快速开始

### 方式一（推荐）：双击脚本

- `start_backend.bat`：自动创建 venv、装依赖、启动后端（http://localhost:8000）
- `start_frontend.bat`：自动装依赖、启动前端（http://localhost:5173）

先启动后端，再启动前端，然后浏览器打开 http://localhost:5173。

### 方式二：手动命令

后端（终端在项目根目录下）：
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r ..\requirements.txt
uvicorn app.main:app --reload --port 8000
```

前端：
```bash
cd frontend
npm install
npm run dev
```

> 第一次使用：把 `.env.example` 复制为 `backend/.env` 并填入你的 API Key（见下方配置说明）。

### 方式三：Docker Compose（Linux 虚拟机部署）

前置条件：Linux 虚拟机已安装 Docker Engine 和 Docker Compose v2（`docker compose version` 可用）。

```bash
cd ecom-image-agent
cp .env.example backend/.env
nano backend/.env                 # 填入 DEEPSEEK_API_KEY、IMAGE_API_KEY 等
docker compose up -d --build
docker compose ps
```

访问地址：

- 前端：`http://<虚拟机IP>:8080`
- 后端健康检查（仅虚拟机本机）：`http://127.0.0.1:8000/health`
- 接口文档（仅虚拟机本机）：`http://127.0.0.1:8000/docs`

如果从宿主机访问，虚拟机防火墙需要放行 `8080` 端口，例如 Ubuntu：

```bash
sudo ufw allow 8080/tcp
```

容器结构：

- `frontend`：Nginx 托管 Vue 构建产物并监听 `8080`，把 `/api/` 反向代理到 `127.0.0.1:8000`
- `backend`：FastAPI + Uvicorn 单 worker，仅监听 `127.0.0.1:8000`
- 两个容器使用 host 网络，兼容缺少 `br_netfilter` 的旧版 RHEL/CentOS 内核
- `backend/data`、`backend/uploads`、`backend/outputs` 通过 Compose 挂载持久化
- Compose 内使用 SQLite，不依赖 Redis

常用运维命令：

```bash
docker compose logs -f --tail=200    # 查看日志
docker compose restart                # 重启（不会重新加载 backend/.env）
docker compose up -d --force-recreate backend  # 修改 backend/.env 后重建后端使其生效
docker compose up -d --build          # 更新代码后重新构建并启动
docker compose down                   # 停止（保留挂载数据）
```

## 账户与权限

系统提供两类配置式账户：

- 管理员：新建/删除知识库、上传/删除资料、编辑知识库模板、使用全部功能
- 员工：对话、画廊、查看与检索知识库、下载模板，不能新建库或修改模板

默认账户（部署后请在 `backend/.env` 修改密码并重建后端）：

```env
ADMIN_USERNAME=admin
ADMIN_PASSWORD=Admin@123456
EMPLOYEE_USERNAME=employee
EMPLOYEE_PASSWORD=Employee@123456
AUTH_SECRET=请替换为随机长字符串
```

模板保存在 SQLite 的 `kb_templates` 表中：内置库自动初始化模板，新建自定义库自动生成通用模板，管理员可在知识库页面点击“编辑模板”修改。

## 配置说明（backend/.env）

| 变量 | 说明 |
|---|---|
| `LLM_MODEL` | 默认模型 ID，推荐 `provider:model`，如 `deepseek:deepseek-chat`、`openai:gpt-4.1-mini`、`qwen:qwen-plus` |
| `DEEPSEEK_API_KEY` / `DEEPSEEK_MODELS` | DeepSeek 密钥与模型列表，例如 `deepseek-v4-flash,deepseek-chat` |
| `OPENAI_API_KEY` / `OPENAI_MODELS` | OpenAI 密钥与模型列表，例如 `gpt-4.1-mini,gpt-4.1` |
| `DASHSCOPE_API_KEY` / `DASHSCOPE_MODELS` | 通义千问密钥与模型列表；未填 `DASHSCOPE_API_KEY` 时复用 `IMAGE_API_KEY` |
| `MOONSHOT_API_KEY` / `MOONSHOT_MODELS` | Kimi / Moonshot 密钥与模型列表 |
| `ZHIPU_API_KEY` / `ZHIPU_MODELS` | 智谱 GLM 密钥与模型列表 |
| `SILICONFLOW_API_KEY` / `SILICONFLOW_MODELS` | SiliconFlow 密钥与模型列表 |
| `CUSTOM_LLM_API_KEY` / `CUSTOM_LLM_BASE_URL` / `CUSTOM_LLM_MODELS` | 任意 OpenAI 兼容供应商；`CUSTOM_LLM_LABEL` 可自定义显示名 |
| `IMAGE_API_KEY` | 阿里云百炼（DashScope）密钥（生图/换背景/视觉） |
| `IMAGE_BASE_URL` | 默认 `https://dashscope.aliyuncs.com` |
| `IMAGE_MODEL` | 生图模型，默认 `qwen-image-2.0`（可换 `wan2.2-t2i-flash` 更便宜） |
| `IMAGE_EDIT_MODEL` | 换背景模型，当前默认 `qwen-image-2.0` |
| `VISION_MODEL` | 视觉识别模型，当前默认 `qwen3-vl-plus` |
| `VISION_REVIEW_MODEL` | 商品一致性审图模型，默认 `qwen3-vl-plus`；不可用时自动回退 `VISION_MODEL` |
| `ASR_MODEL` | 语音识别模型，默认 `qwen-audio-3.0-asr-flash`（按音频秒数计费） |
| `STORAGE_BACKEND` | 存储后端：`redis`（默认，企业级）/ `sqlite`（本地兜底） |
| `REDIS_URL` | Redis 地址，默认 `redis://127.0.0.1:6379/0` |
| `KB_THRESHOLD` | 知识库检索阈值（0~1），默认 `0.6`，真匹配才注入 |
| `MEMORY_MAX` | 长期记忆上限条数，默认 `50`，超出按最近使用淘汰 |
| `MEMORY_SUMMARY_THRESHOLD` | 长对话摘要触发阈值（消息数），默认 `24` |
| `MEMORY_SUMMARY_KEEP` | 摘要后保留的原文条数，默认 `12` |

## HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/models` | 返回可配置的 LLM 模型目录与生图模型配置（不含密钥） |
| POST | `/api/chat` | L2 Agent 对话（可带商品图、`model_id` 指定模型） |
| POST | `/api/regenerate` | 手动重试：重放最后一次生图/换背景并重新质检 |
| GET | `/api/sessions` | 会话列表（侧边栏） |
| GET | `/api/sessions/{id}` | 会话详情（恢复对话） |
| DELETE | `/api/sessions/{id}` | 删除会话及关联文件 |
| POST | `/api/generate` | 文生图（快捷模式，已下线，接口备用） |
| POST | `/api/change-bg` | 换背景（快捷模式，已下线，接口备用） |
| POST | `/api/describe` | 视觉识别商品 |
| POST | `/api/asr` | 语音转文字（上传 wav/mp3/opus，返回文本与时长） |
| GET | `/api/events` | 事件账本（L1 原始流水，可按会话过滤，审计回放） |
| GET | `/api/memory` | 长期记忆列表（按最近使用排序） |
| POST | `/api/memory` | 手动添加记忆（kind + content） |
| DELETE | `/api/memory/{id}` | 删除记忆（遗忘） |
| POST | `/api/kb/libraries` | 新建知识库（负责人） |
| GET | `/api/kb/libraries` | 知识库列表（含文档数） |
| DELETE | `/api/kb/libraries/{lib_id}` | 删除库及其下文档/向量 |
| POST | `/api/kb/upload` | 上传资料到指定库（txt/md/csv，切分+向量化） |
| GET | `/api/kb/documents` | 知识库文档列表 |
| POST | `/api/kb/search` | 知识库检索测试（可按库过滤，返回片段+相关度+是否达阈值） |
| DELETE | `/api/kb/{doc_id}` | 删除文档及其向量 |
| GET | `/api/tasks` / `/api/tasks/{id}` | 任务状态（快捷模式备用） |
| GET | `/api/images` / `/api/images/{name}` | 图片列表 / 取图 |



## 🧠 长期记忆 · 存储设计

**长期记忆存 SQLite（`backend/data/sessions.db` 的 `memories` 表），持久落盘、不设 TTL；Redis 只做会话缓存，不参与长期记忆。**

| 类型 | 存什么 | 现在 | 上云后 |
|---|---|---|---|
| 关系型 | 记忆事实本体（谁/类型/内容/时间/来源） | SQLite `memories` 表 | PostgreSQL / MySQL |
| 向量 | 记忆语义向量（按相关性检索用） | SQLite 向量 BLOB（复用 kb 方案） | pgvector / Redis Stack |
| 缓存 | 最近常用记忆热缓存（可选加速） | 不用 | Redis（只加速，主存仍是 DB） |

设计要点：
- **事实本体必须存数据库**：可查询、可更新、可删、可审计、可按用户隔离（user_id 预留）
- **向量只是检索索引**，不是记忆本身——丢了可从文本重建
- **记忆不存进模型**：LLM 不"记住"用户，是 Agent 每次对话前从 DB 读出记忆拼进上下文（外部记忆模式）
- 呼应"账本与视图"：SQLite 是账本（事实源），记忆/会话/知识库都是它的视图；Redis 只是临时数据的加速层

## 🧪 测试数据（`test-data/`）

| 文件 | 说明 |
|---|---|
| `test-data/商品库_常见IP测试数据.csv` | 15 个常见 IP 系列 × 5 款商品，共 75 条：三丽鸥、迪士尼经典/治愈系/公主、皮克斯、宝可梦、LINE FRIENDS、吉伊卡哇、史努比、哆啦A梦、蜡笔小新、小黄人、泡泡玛特、奥特曼、变形金刚 |
| `test-data/品牌视觉规范_常见IP测试.md` | 15 个 IP 系列的测试视觉规范（建议主色、风格、禁止项、商品适配） |
| `test-data/generate_ip_test_data.py` | 测试数据生成脚本，可继续扩充 IP 与商品模板 |

> ⚠️ 测试数据为内部 RAG 测试构造的近似值，不是品牌官方资料。正式商用必须取得相应 IP 授权并核对品牌方最新规范，不得宣传为“官方正版”。

## Roadmap

- [x] 项目骨架（前后端 + 编排层）
- [x] L2 Agent：多轮对话 + 意图理解 + 工具调用
- [x] 文生图 / 保留商品换背景
- [x] 视觉识别商品（qwen3-vl-plus）
- [x] 会话持久化（SQLite）+ 删除对话
- [x] Codex 风格布局（折叠/分组/主题色/变体折叠）
- [x] 半自动审图重试（质检标注 + 手动重新生成）
- [x] 企业级存储升级（Redis 会话/任务 + SQLite 兜底 + 旧数据迁移）
- [x] 语音输入（多模态：浏览器录音 → qwen-audio ASR 转写 → 回填确认）
- [x] 记忆管理（跨会话偏好：自动抽取/去重/注入/遗忘；长对话摘要压缩）
- [x] 记忆 V2：情景反馈（出图反馈避免重蹈覆辙）+ 事件账本（可回放）+ 记忆向量检索（缺向量自愈回填）
- [x] 知识库 RAG（多库：商品库/品牌视觉规范库/活动库/自建库；切分 → qwen3.7-text-embedding 向量化 → Agent 按问题类型自动选库，阈值默认 0.6 可配置；指定库未命中也统一处理）


## 🧩 项目难点与踩坑记录（面试素材）

> 按「问题 → 排查 → 解决 → 面试怎么讲」记录开发中遇到的真实问题。被问"项目难点"时挑 2-3 个讲透即可，重点是**排查思路**而不是结果。
> 以后遇到新问题，复制下面任一模板追加即可。

### 1. 语音输入采不到声音（ScriptProcessor 的坑 → 换 MediaRecorder）
- **问题**：点 🎤 录音说话，转写始终失败，发出去的音频是空的；真机（真实麦克风）上一直提示"没有采集到声音"。
- **排查**：先用百炼官方中文示例音频直接调后端 `/api/asr`，确认后端转写链路正常 → 把问题定位到前端录音；用 Edge headless + 假麦克风（CDP 驱动）复现，发现 `onaudioprocess` 采到的有效采样数为 0。
- **原因（两层）**：① `createScriptProcessor(4096, 0, 1)` 第 2 个参数是**输入声道数**，传 `0` 表示"没有输入声道"，一个采样都采不到（Web Audio 规范），浏览器不报错属于静默失败；② 修复为 1 声道后假麦克风能采到，但**真实浏览器上 ScriptProcessor 作为已废弃 API 仍不稳定**。
- **解决（最终方案）**：放弃 ScriptProcessor，改用 **MediaRecorder**（浏览器一等公民 API）直接输出 `webm/opus`；用 CDP 假麦克风实测确认百炼 `qwen-audio-3.0-asr-flash` 的 `format=opus` **可以直接识别 webm/opus**，无需转码。附带做了"完全静音/空录音"兜底提示。
- **面试怎么讲**：体现「分层定位 + 可复现实验（假麦克风/CDP）+ 不迷信"能跑通"而换更稳的官方 API + 选型前用实验验证格式兼容」——先修复 bug，再因为可靠性主动换技术方案。

### 2. Redis 升级后"看起来没生效"（venv 缺依赖，静默回退 SQLite）
- **问题**：代码改成了"Redis 优先 / SQLite 兜底"，Redis 服务也开着，但会话还是没进 Redis。
- **排查**：用项目 venv 的 Python 调 `redis_ready()`，返回 `False`；用全局 Python 测又是 `True`。
- **原因**：`requirements.txt` 加了 `redis>=5.0` 但 venv **没重新装依赖**，`import redis` 抛 ModuleNotFoundError，被 `try/except` 吞掉后静默回退 SQLite——代码没问题，是环境没同步。
- **解决**：`pip install -r requirements.txt` 装齐依赖；把"装依赖"写进启动脚本，避免环境不一致。
- **面试怎么讲**：体现「环境与代码一致性意识 + 不盲目改代码，先确认是代码问题还是环境问题」。

### 3. 语音识别模型选型（paraformer 要公网 URL，qwen-audio 支持 Base64 直传）
- **问题**：本地项目录音文件不是公网 URL，但 Paraformer 非实时接口只认 `file_urls`，不支持本地文件/Base64。
- **排查**：查官方文档发现 Paraformer 有上传接口（oss:// 临时 URL，48h 有效、100 QPS 限流，不适合生产），换思路找支持直传的模型。
- **解决**：改用 `qwen-audio-3.0-asr-flash`——同走 multimodal-generation 接口，支持 `data:audio/wav;base64,...` **Base64 直传**，无需公网 URL 和 ffmpeg，按音频秒数计费（约 0.0002 元/秒）。
- **面试怎么讲**：体现「先读文档确认接口约束（避免无效开发）+ 选型时考虑本地/生产的适配成本」。

### 4. 保留商品换背景（参考图编辑链路）
- **问题**：需求是"上传商品图 → 只换背景、商品必须原样保留"，普通文生图会把商品也改掉。
- **解决**：拆成两条链路——纯文生图（qwen-image-2.0）和**保留商品换背景**（`IMAGE_EDIT_MODEL`，当前默认 `qwen-image-2.0`，输入原图 + 场景指令），由 Agent 意图理解自动选路；换背景后商品保真度经实测验证。
- **面试怎么讲**：体现「把需求拆成可验证的能力边界，而不是一个模型硬扛所有场景」。

### 5. 半自动审图重试（成本与体验的权衡）
- **问题**：AI 生图质量不稳定，直接交付可能翻车；全自动重试又烧钱。
- **解决**：生成后自动质检（qwen3-vl 检查商品保真 + 需求符合度），**不合格标注原因、由用户手动点"重新生成"**——半自动，既兜底质量又控制成本。
- **面试怎么讲**：体现「工程上做成本/体验权衡，而不是无脑全自动」。

### 6. 多模态输入"先回填确认再执行"（防误识别烧钱）
- **问题**：语音识别不可能 100% 准，如果识别文本直接触发生图，误识别会白烧生图费用。
- **解决**：语音转写结果**先回填输入框让用户确认/编辑**，再走 Agent 链路。
- **面试怎么讲**：体现「对 API 成本的敏感度 + 以用户确认为安全边界的交互设计」。

### 7. 删除会话防误删文件（路径白名单）
- **问题**：删除会话时要连带清理商品图/生成图，但直接拼路径删有误删风险。
- **解决**：只允许删除 `uploads/`、`outputs/` 目录内的单文件（`_safe_unlink` 白名单校验），防止越界删除。
- **面试怎么讲**：体现「安全意识，危险操作要加防护」。

### 8. 会话存储升级的平滑迁移（SQLite → Redis，幂等）
- **问题**：从 SQLite 换到 Redis，用户的历史会话不能丢。
- **解决**：启动时执行幂等迁移 `migrate_sqlite_to_redis()`（已存在则跳过、不删 SQLite），Redis 不可用时自动回退 SQLite 兜底。
- **面试怎么讲**：体现「存储升级要考虑兼容与回滚，不是一把梭」。

### 9. "最新生成图"缩略图显示的是最旧的图（实时对话与恢复路径不一致）
- **问题**：聊天里的"最新生成图"缩略图，在**实时对话**中显示的其实是整个会话的**第一张（最旧）**图。
- **排查**：后端 `run_chat` 返回的是 `session.images`（**会话累计的全部图片**，旧的在前），前端把整段塞进最新一条消息并取 `images[0]`；而数据库里每条消息只存**本轮**生成的 `turn_images`——所以刷新恢复后显示正常、实时对话却错，两个路径行为不一致。
- **解决**：统一数据契约——后端只返回本轮生成的 `turn_images`；前端缩略图取该轮**最后一张**（本轮最新生成）。
- **面试怎么讲**：体现「前后端数据契约一致性 + 实时路径与持久化（刷新恢复）路径必须同源，不能一条对一条错」。
### 10. RAG 检索要不要"命中就注入"？（阈值 + 交给用户闭环）
- **问题**：如果用户要生成的商品刚好含知识库关键词，但知识库里并没有这个商品（或无关），强行注入知识库内容会扭曲生成结果、与用户预期不符。
- **决策**：不做"关键词命中即注入"的硬兜底。检索结果带相关度分数，**只有最高分 ≥ 阈值才算真匹配才注入**（阈值做成配置 KB_THRESHOLD，默认 0.6）；无匹配时按用户提供的商品图/描述正常生成，并轻提示"知识库暂无该商品资料，可让负责人上传更新"——形成"生成 → 发现缺口 → 提示 → 负责人补资料 → 下次命中"的运营闭环。
- **阈值校准教训**：初版阈值拍脑袋定 0.8，实测发现该 embedding 模型下**精确商品名检索最高也只有 ~0.79**（200 条商品库实测分布：精确商品名 0.79、具体品类 0.75-0.77、泛品牌词 0.56、无关 0.54），0.8 会导致所有真实命中都被拒。**阈值必须基于实测分数分布校准**，最终按数据调到 0.6 并做成配置项。
- **面试怎么讲**：体现「RAG 的 precision/recall 权衡——生成场景宁可查不到就不查，也不冒险注入错误上下文」+「阈值要拿实测数据校准，不能拍脑袋」+「知识库是运营闭环而不是一次性建设」。
### 11. Embedding 批量调用踩到接口上限（200 条一次传报 400）
- **问题**：上传 200 条商品 CSV 时，知识库入库失败，报 `400 Bad Request`（DashScope embeddings）。
- **排查**：逐档测试批量大小，发现 **16 条/请求 OK，25 条/请求 400** → 接口有单次输入条数上限。
- **解决**：`embed_texts` 自动分批（每批 16 条），并按返回的 `index` 排序保证顺序一致。
- **面试怎么讲**：体现「外部 API 有隐藏的批量限制，不能想当然一把梭；要实测确认边界 + 做自动分批的健壮设计」。

### 12. 页面状态不同步（切换页面后残留/不跳转）
- **问题**：① 从知识库页点"新建对话"不回到对话页；② 切换知识库后，上传成功提示还残留；③ 清空检索词后，上一次检索结果还停留。
- **排查**：①②是**漏了状态重置**——`newChat()` 没把 `mode` 切回 `chat`（对比 `openSession()` 有），切换库时没清 `uploadMsg`；③是**没监听输入清空**。
- **解决**：统一"上下文变化时重置关联状态"：切库清上传提示、清空检索词清结果、新建对话回对话页（`watch` + 状态重置）。
- **面试怎么讲**：体现「前端状态管理意识：不同入口/上下文切换时要同步重置状态，避免残留与跳转不一致」。
### 13. 记忆向量"时有时无"（embedding 瞬时失败 → 自愈回填）
- **问题**：个别对话后记忆没存进向量，导致向量检索时"部分记忆不参与排序"，且该次响应 `memorized` 返回空。
- **排查**：隔离单测 `merge_new_preferences` 正常 → 定位为对话当时 `embed_texts` 瞬时失败（被 except 吞掉）→ 记忆照存但向量缺失。
- **解决**：检索前 `_backfill_vectors()` 自动给缺失向量的记忆补向量（自愈）；embedding 失败不阻断记忆写入，只影响"缺向量期间的检索"。
- **面试怎么讲**：体现「外部依赖瞬时故障要容错 + 数据自愈（不是修完就完，而是让系统自己补齐）」+「向量是索引不是本体，丢了可从文本重建」。
## 成本提醒

- 生图/换背景按张计费：`wan2.2-t2i-flash` 便宜（几分/张），`qwen-image-2.0` 稍贵但质量更好；审图优先调用 `VISION_REVIEW_MODEL`（当前 `qwen3-vl-plus`），不可用时回退 `VISION_MODEL`；审图按次计费，建议重点关注高价值商品。
- 手动"重新生成"会再生成一张并再次质检，注意控制重试次数。

