# 电商生图 Agent（Ecom Image Agent）

> 一个面向电商商品营销图场景的多模态 Agent Demo：支持对话式文生图、商品保真换背景、视觉识别、严格审图、知识库 RAG、长期记忆、语音输入、多模型选择、管理员/员工权限以及 Docker 部署。

## 界面截图与演示案例

### 1. 对话生图

用户输入商品描述后，Agent 自动调用文生图模型、生成图片并执行质检，通过后在对话中显示缩略图和质检结果。

![对话生图](docs/screenshots/chat-generation.png)

### 2. 商品换背景前后对比

下图是真实测试案例：原图为光滑白瓷马克杯，AI 将背景替换为木质咖啡馆桌面后，背景和氛围符合要求，但自动审图发现杯子釉面变成颗粒/磨砂质感，商品主体与原图不一致，因此标记为“未通过”，不会当作合格结果交付。

![换背景前后对比](docs/screenshots/edit-before-after.png)

### 3. 知识库与阈值检索

知识库支持多库、模板下载、管理员编辑模板与检索测试；低于 `0.6` 阈值的结果只展示不注入，达到阈值的片段标记为“可注入”。

![知识库检索](docs/screenshots/knowledge-base.png)

### 三步演示流程

1. **对话生图**：登录后进入对话页，选择模型，输入“生成一张纯白色陶瓷马克杯商品主图”，查看生成图和质检状态。
2. **上传商品图换背景**：在输入区点击“添加商品图”，上传商品原图并描述目标场景；系统强制走图像编辑并对比商品一致性。
3. **知识库检索**：管理员进入商品知识库，上传商品/品牌资料，检索 `hello kitty` 等关键词，查看可注入与低于阈值片段。

## 功能一览

- **L2 Agent 对话**：多轮对话 + 意图理解 + OpenAI 兼容 function calling，自动选择文生图、换背景、识别商品和知识库检索
- **多 LLM 模型可选**：内置 DeepSeek、OpenAI、通义千问、Kimi、智谱 GLM、SiliconFlow，并支持自定义 OpenAI 兼容接口；每个供应商可配置多个模型
- **商品一致性优先**：当前会话存在商品原图时，从 Agent 工具列表中移除文生图并强制走图像编辑链路，后端再做一次拦截
- **严格商品审图**：有原图时对比轮廓、比例、部件数量、颜色、材质、Logo/文字；审图解析失败默认不通过
- **多库知识库（RAG）**：商品库、品牌视觉规范库、活动库及自定义库；阈值默认 `0.6`，只向 Agent 注入达到阈值的片段
- **知识库模板管理**：内置库自动初始化专用模板，自定义库自动生成通用模板，管理员可在页面编辑并保存模板
- **长期记忆**：自动抽取风格、场景、品牌、习惯和反馈偏好，支持 embedding 去重、向量检索、自动摘要和上限淘汰
- **语音输入**：浏览器 MediaRecorder 录音，调用阿里云百炼 `qwen-audio-3.0-asr-flash` 转写，结果回填输入框供确认
- **账户与权限**：管理员 / 员工两种角色；所有业务接口要求登录，知识库写操作和模板编辑仅管理员可执行
- **持久化与部署**：SQLite、上传图片和生成图片落在挂载目录；支持 Windows 本地运行与 Linux Docker Compose 部署
- **现代前端**：Vue 3 + Vite，包含对话、上传文件、语音输入、模型选择、画廊、知识库、记忆和设置面板

## 账户与权限

当前使用 `.env` 配置式账户，通过 HMAC 签名的 HttpOnly Cookie 保持登录态。

| 角色 | 默认账号 | 能力 |
|---|---|---|
| 管理员 | `admin / Admin@123456` | 使用全部功能；新建/删除知识库、上传/删除知识库资料、编辑模板 |
| 员工 | `employee / Employee@123456` | 对话、上传商品图、生图/换背景、语音输入、画廊、查看/检索知识库、下载模板；可删除会话和添加/删除共享长期记忆；不能新建/删除库、上传/删除知识库资料或编辑模板 |

> 默认账号与密码仅用于本地 Demo，请在部署前修改 `ADMIN_PASSWORD`、`EMPLOYEE_PASSWORD` 和 `AUTH_SECRET`。使用 HTTPS 时设置 `COOKIE_SECURE=true`。
>
> 当前会话、记忆和画廊仍是共享数据模型：员工删除会话或记忆会影响所有账号看到的数据，生产环境需要按 `user_id` 做数据隔离。

## 架构

```mermaid
flowchart LR
    U["用户：登录 / 对话 / 上传商品图"] --> FE["Vue 3 前端"]
    FE --> BE["FastAPI 后端"]
    BE --> AUTH["登录认证与 RBAC"]
    BE --> AG["L2 Agent 编排"]
    AG --> LLM["多供应商 LLM：DeepSeek / OpenAI / 通义千问 / Kimi / 智谱 / 自定义"]
    AG --> T1["工具：文生图"]
    AG --> T2["工具：商品保真编辑"]
    AG --> T3["工具：商品识别"]
    AG --> T4["工具：知识库检索"]
    T1 --> RV["商品审图"]
    T2 --> RV
    T3 --> VLM["视觉模型 qwen3-vl-plus"]
    T4 --> KB["SQLite 知识库 + qwen3.7-text-embedding"]
    BE --> DB[("SQLite / data / uploads / outputs")]
    FE --> ASR["语音识别 qwen-audio-3.0-asr-flash"]
```

## 模型角色与默认配置

| 角色 | 配置项 | 当前默认值 | 说明 |
|---|---|---|---|
| Agent 主模型 | `LLM_MODEL` | `deepseek:deepseek-v4-flash` | 意图理解、工具调用、提示词、记忆抽取与摘要 |
| 文生图 | `IMAGE_MODEL` | `qwen-image-2.0` | 无商品原图时生成创意图 |
| 图像编辑 | `IMAGE_EDIT_MODEL` | `qwen-image-2.0` | 参考图编辑，保留商品主体更换背景 |
| 商品识别 | `VISION_MODEL` | `qwen3-vl-plus` | 商品描述识别 |
| 商品审图 | `VISION_REVIEW_MODEL` | `qwen3-vl-plus` | 商品一致性严格审图；调用失败可回退 `VISION_MODEL` |
| 语音识别 | `ASR_MODEL` | `qwen-audio-3.0-asr-flash` | 语音转文字 |
| Embedding | `kb.py` 中 `EMBED_MODEL` | `qwen3.7-text-embedding` | 知识库与长期记忆向量检索，当前固定配置 |

Agent 主模型支持前端下拉切换；其他模型通过 `backend/.env` 配置。修改 `.env` 后需重建后端容器，不能只执行 `restart`。

## 知识库与模板

### 默认知识库

1. 商品库
2. 品牌视觉规范库
3. 活动库

管理员可以创建自定义知识库。点击“全部”只用于查看所有文档，不显示上传功能；点击具体库后才显示上传、下载模板和编辑模板操作。

### 模板

模板保存在 SQLite 的 `kb_templates` 表中：

- 商品库 → `商品库上传模板.csv`
- 品牌视觉规范库 → `品牌视觉规范模板.md`
- 活动库 → `活动库上传模板.csv`
- 自定义库 → 自动创建通用模板

管理员可以在页面点击“编辑模板”修改文件名和内容。员工只能下载模板。

### 支持格式

- `.txt`
- `.md` / `.markdown`
- `.csv`：第一行为表头，每一行作为一条独立资料切片

### 阈值规则

- `KB_THRESHOLD` 默认 `0.6`
- 检索结果仍返回 top-k 用于页面测试展示
- 每条结果带 `injectable` 标记，只有分数达到阈值的片段进入 `injectable_hits`
- Agent 只接收 `injectable_hits`，低于阈值的片段不会进入模型上下文

### 示例数据

`test-data/` 提供 15 个常见 IP 系列的内部测试数据：

- `商品库_常见IP测试数据.csv`：15 × 5 = 75 条商品资料
- `品牌视觉规范_常见IP测试.md`：15 个 IP 视觉规范片段
- `generate_ip_test_data.py`：可继续扩展的生成脚本

覆盖三丽鸥、迪士尼经典/治愈系/公主、皮克斯、宝可梦、LINE FRIENDS、吉伊卡哇、史努比、哆啦A梦、蜡笔小新、小黄人、泡泡玛特、奥特曼、变形金刚。

> 测试数据为近似构造，不是品牌官方资料。正式商用前必须取得相应授权并核对品牌方最新规范。

## 快速开始

### 第 0 步（所有方式必做）：创建并填写 backend/.env

在项目根目录执行：

```powershell
Copy-Item .env.example backend\.env
notepad backend\.env
```

至少填写当前使用的 LLM 模型 Key 和 `IMAGE_API_KEY`，并修改默认账户密码与 `AUTH_SECRET`。如果未填写 Key，页面虽然能启动，但对话和生图会返回“模型未配置”。

### 方式一：Windows 一键脚本

- `start_backend.bat`：创建虚拟环境、安装依赖、启动 FastAPI（`http://localhost:8000`）
- `start_frontend.bat`：安装依赖、启动 Vite（`http://localhost:5173`）

首次运行 `start_backend.bat` 时，如果不存在 `backend\.env`，脚本会自动从 `.env.example` 生成并提示先填写 Key；填好保存后再次运行即可。先启动后端，再启动前端。

### 方式二：手动运行

先复制并填写环境变量：

```powershell
Copy-Item .env.example backend\.env
notepad backend\.env
```

后端：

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

### 方式三：Docker Compose

前置条件：已安装 Docker Engine 和 Docker Compose v2，并且已完成第 0 步的 `backend/.env` 配置。

```bash
# 如果前面还没创建过，先执行：
cp .env.example backend/.env
nano backend/.env

docker compose up -d --build
docker compose ps
```

访问：

- 前端：`http://<服务器IP>:8080`
- 后端健康检查仅本机：`http://127.0.0.1:8000/health`

部署结构：

- `frontend`：Nginx 托管构建产物并监听 `8080`，将 `/api/` 代理到 `127.0.0.1:8000`
- `backend`：FastAPI + Uvicorn 单 worker，仅监听 `127.0.0.1:8000`
- 单机部署使用 host 网络，兼容缺少 `br_netfilter` 的旧版 RHEL/CentOS 内核
- 数据持久化目录：
  - `./backend/data`
  - `./backend/uploads`
  - `./backend/outputs`

常用运维命令：

```bash
docker compose logs -f --tail=200
docker compose up -d --build
docker compose up -d --force-recreate backend   # 修改 backend/.env 后使用
docker compose down                             # 停止并保留挂载数据
```

## 配置说明（backend/.env）

### 账户与权限

| 变量 | 说明 |
|---|---|
| `AUTH_SECRET` | Cookie 签名密钥，生产环境必须替换为随机长字符串 |
| `SESSION_TTL_DAYS` | 登录有效期，默认 7 天 |
| `COOKIE_SECURE` | HTTPS 部署时设为 `true` |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` / `ADMIN_DISPLAY_NAME` | 管理员账号 |
| `EMPLOYEE_USERNAME` / `EMPLOYEE_PASSWORD` / `EMPLOYEE_DISPLAY_NAME` | 员工账号 |

### 模型供应商（OpenAI 兼容接口）

| 变量 | 说明 |
|---|---|
| `LLM_MODEL` | 默认模型 ID，推荐 `provider:model` |
| `DEEPSEEK_API_KEY` / `DEEPSEEK_MODELS` | DeepSeek 密钥与模型列表 |
| `OPENAI_API_KEY` / `OPENAI_MODELS` | OpenAI 密钥与模型列表 |
| `DASHSCOPE_API_KEY` / `DASHSCOPE_MODELS` | 通义千问模型；未配置时复用 `IMAGE_API_KEY` |
| `MOONSHOT_API_KEY` / `MOONSHOT_MODELS` | Kimi / Moonshot |
| `ZHIPU_API_KEY` / `ZHIPU_MODELS` | 智谱 GLM |
| `SILICONFLOW_API_KEY` / `SILICONFLOW_MODELS` | SiliconFlow |
| `CUSTOM_LLM_API_KEY` / `CUSTOM_LLM_BASE_URL` / `CUSTOM_LLM_MODELS` | 自定义 OpenAI 兼容接口 |

### 生图、视觉与语音

| 变量 | 说明 |
|---|---|
| `IMAGE_API_KEY` | 阿里云百炼 DashScope 密钥（生图/编辑/视觉/Embedding/ASR） |
| `IMAGE_BASE_URL` | 默认 `https://dashscope.aliyuncs.com` |
| `IMAGE_MODEL` | 文生图模型，默认 `qwen-image-2.0` |
| `IMAGE_EDIT_MODEL` | 参考图编辑模型，默认 `qwen-image-2.0` |
| `VISION_MODEL` | 商品识别模型，默认 `qwen3-vl-plus` |
| `VISION_REVIEW_MODEL` | 商品审图模型，默认 `qwen3-vl-plus` |
| `ASR_MODEL` | 语音识别模型，默认 `qwen-audio-3.0-asr-flash` |

### 存储与检索

| 变量 | 说明 |
|---|---|
| `STORAGE_BACKEND` | `sqlite` 或 `redis`；Docker Compose 单机默认覆盖为 `sqlite` |
| `REDIS_URL` | Redis 地址 |
| `KB_THRESHOLD` | 知识库注入阈值，默认 `0.6` |
| `MEMORY_MAX` | 长期记忆上限，默认 50 |
| `MEMORY_SUMMARY_THRESHOLD` | 长对话摘要触发消息数，默认 24 |
| `MEMORY_SUMMARY_KEEP` | 摘要后保留原文消息数，默认 12 |

## HTTP 接口

除 `/health` 和 `/api/auth/login`、`/api/auth/me`、`/api/auth/logout` 外，其余业务接口都需要登录 Cookie。表中“登录”表示管理员和员工均可访问，“管理员”表示员工访问会返回 403。

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/health` | 公开 | 后端健康检查 |
| POST | `/api/auth/login` | 公开 | 登录并写入 HttpOnly Cookie |
| GET | `/api/auth/me` | 公开（校验 Cookie） | 当前用户信息；未登录返回 401 |
| POST | `/api/auth/logout` | 公开 | 清除登录 Cookie |
| GET | `/api/models` | 登录 | LLM 模型目录与媒体模型配置 |
| POST | `/api/chat` | 登录 | Agent 对话，可带商品图与 `model_id` |
| POST | `/api/regenerate` | 登录 | 重放上次生图/编辑并重新审图 |
| POST | `/api/describe` | 登录 | 视觉识别商品 |
| POST | `/api/asr` | 登录 | 语音转文字 |
| GET | `/api/sessions` | 登录 | 会话列表 |
| GET | `/api/sessions/{session_id}` | 登录 | 会话详情与历史消息 |
| DELETE | `/api/sessions/{session_id}` | 登录 | 删除会话及关联图片（员工也可操作） |
| GET | `/api/tasks` | 登录 | 历史快捷任务列表（旧快捷模式保留） |
| GET | `/api/tasks/{task_id}` | 登录 | 单个快捷任务状态 |
| POST | `/api/generate` | 登录 | 旧快捷模式文生图接口（保留） |
| POST | `/api/change-bg` | 登录 | 旧快捷模式换背景接口（保留） |
| GET | `/api/memory` | 登录 | 长期记忆列表 |
| POST | `/api/memory` | 登录 | 手动添加长期记忆（员工也可操作） |
| DELETE | `/api/memory/{memory_id}` | 登录 | 删除/遗忘长期记忆（员工也可操作） |
| GET | `/api/events` | 登录 | 事件账本流水（可按 `session_id` 过滤） |
| GET | `/api/kb/libraries` | 登录 | 知识库列表与模板元数据 |
| POST | `/api/kb/libraries` | 管理员 | 新建知识库（自动创建模板） |
| DELETE | `/api/kb/libraries/{lib_id}` | 管理员 | 删除知识库、文档、向量和模板 |
| GET | `/api/kb/libraries/{lib_id}/template` | 登录 | 读取模板内容 |
| PUT | `/api/kb/libraries/{lib_id}/template` | 管理员 | 更新模板文件名与内容 |
| GET | `/api/kb/libraries/{lib_id}/template/download` | 登录 | 下载模板文件 |
| POST | `/api/kb/upload` | 管理员 | 上传知识库文档并向量化 |
| GET | `/api/kb/documents` | 登录 | 知识库文档列表（可按库过滤） |
| DELETE | `/api/kb/{doc_id}` | 管理员 | 删除文档及其向量 |
| POST | `/api/kb/search` | 登录 | 检索测试，返回 top-k、`injectable_hits` 和阈值信息 |
| GET | `/api/images` | 登录 | 生成图片列表（画廊） |
| GET | `/api/images/{filename}` | 登录 | 读取指定生成图片文件 |

## 测试

```bash
cd backend
.venv\Scripts\python.exe -m unittest discover -s tests -v

cd frontend
npm run build
```

后端测试覆盖：

- 多供应商模型解析与请求路由
- 商品原图强制编辑与文生图拦截
- 审图模型回退与 fail-closed
- RAG 阈值与 Agent 仅接收可注入片段
- 登录令牌、未登录 401、员工写操作 403
- 默认/自定义/更新模板存储

## 目录结构

```text
ecom-image-agent/
├── README.md
├── requirements.txt
├── .env.example / .gitignore / .dockerignore
├── docker-compose.yml
├── start_backend.bat / start_frontend.bat
├── backend/
│   ├── Dockerfile
│   ├── app/
│   │   ├── main.py / config.py / auth.py / schemas.py
│   │   ├── db.py / store.py / storage.py
│   │   ├── api/routes.py
│   │   ├── agent/agent.py / orchestrator.py
│   │   └── services/
│   │       ├── model_registry.py / llm.py
│   │       ├── image_gen.py / inpaint.py / review.py
│   │       ├── kb.py / memory.py / ledger.py / asr.py
│   └── tests/
├── frontend/
│   ├── Dockerfile / nginx.conf
│   ├── public/templates/
│   └── src/
│       ├── App.vue / api/client.ts / style.css
│       ├── components/Sidebar.vue / SettingsModal.vue
│       └── views/LoginView.vue / ChatView.vue / KnowledgeView.vue / GalleryView.vue / MemoryView.vue
└── test-data/
```

## 工程实践

- **商品一致性双重保护**：有原图时从工具列表移除文生图，并在工具执行层再次拒绝
- **审图 fail-closed**：模型返回无法解析时不放行；支持强模型失败回退
- **模型上下文隔离**：通过 `ContextVar` 让 Agent、提示词和记忆处理复用当前请求所选模型
- **阈值前后端一致**：展示结果保留 top-k，实际注入只取 `injectable_hits`
- **配置式权限 MVP**：HMAC 签名 HttpOnly Cookie，不要求额外认证依赖
- **模板数据库化**：管理员可维护模板，前端下载直接读取后端数据库内容
- **Docker 持久化**：SQLite、上传图、生成图分别挂载，容器重启不丢数据
- **构建镜像加速**：Dockerfile 支持通过 `PIP_INDEX_URL`、`NPM_REGISTRY` 切换构建源

## 已知限制与后续方向

- 当前是角色权限分层，历史会话和长期记忆仍为账号间共享数据，尚未按 `user_id` 隔离
- 账户来自 `.env`，尚未提供数据库用户管理、修改密码和登录限流
- 长任务使用单进程后台协程，生产环境可引入 Redis + Celery/RQ
- 生图、编辑、视觉、ASR 模型主要通过 `.env` 配置，尚未全部做成前端模型管理
- Embedding 模型目前固定，切换时需要重建知识库与记忆向量
- 尚未接入费用计量、配额、备份恢复和对象存储

## 成本提醒

- 生图、图像编辑、审图、语音和 Embedding 均按调用计费
- 手动“重新生成”会再次调用生图模型和审图模型
- 建议对高价值商品启用更强审图模型，并重点关注 API 用量与额度
