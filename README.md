# Campus Agent

Campus Agent 是一个面向高校审批场景的通用审批任务配置与申请材料包智能初审平台。管理员发布审批任务并配置材料清单、表格模板、字段填写规则、审核规则和审批策略；申请人按任务提交已填写表格与附件材料后，系统自动完成模板识别、字段校验、附件核验、跨文件一致性检查和风险分级，并生成可操作的补正意见。

平台的目标不是直接替代所有审批人员，而是把高频、重复、规则明确的初审工作自动化。新任务上线初期可进入校准期，由 AI 初审并交由管理员复核；当任务积累足够复核样本且错误率低于阈值后，低风险、高置信度的申请可自动通过，高风险、低置信度、规则冲突和抽检样本继续进入人工复核。

## 核心能力

- 统一登录入口：注册时选择管理员或申请人，登录后进入对应工作台。
- 审批任务配置：管理员创建通用审批任务，配置材料要求、表格模板、字段规则、审核规则和审批策略。
- 申请材料包审核：系统同时审核用户填写的表格、上传的附件、证明材料、签字页、盖章页和其他文件。
- 表格与附件协同校验：检查是否使用正确模板、字段是否完整规范、表格内容是否与附件证据一致。
- 多轮补正闭环：用户根据系统反馈反复修改和重新提交，系统保存每轮问题、修复情况和证据来源。
- 可信审批策略：支持校准期复核、错误率统计、自动审批阈值、随机抽检、高风险强制复核和自动降级。
- 审批模板库：管理员可上传标准模板供用户下载，也可让 AI 生成模板草案，经确认后发布。
- 结构化审核输出：AI 输出缺失项、字段错误、一致性问题、风险等级、补正建议和证据链，系统再渲染为用户和管理员可读的审核意见。

## 业务流程

```text
管理员创建审批任务
  -> 配置表格模板、附件要求、字段填写规则、审核规则、审批策略
  -> 发布任务和可下载模板
  -> 申请人下载模板并提交申请材料包
  -> 系统解析表格与附件
  -> AI 初审 + 结构化规则校验
  -> 有问题：生成补正清单，申请人修改后重新提交
  -> 达标：进入自动审批或待复核队列
  -> 管理员抽检、复核、通过、驳回或归档
```

## 系统架构

```text
frontend
  React + TypeScript + Vite + Ant Design
  统一登录页、管理员工作台、申请人工作台、审批任务配置、模板库、材料包提交、补正反馈、审核队列

backend
  FastAPI + SQLAlchemy + Pydantic
  用户与权限、审批任务、模板库、材料包提交、AI 初审、补正轮次、可信审批策略、管理员复核

data
  PostgreSQL
  用户、审批任务、表格模板、字段规则、附件要求、审核规则、审批策略、申请材料包、补正轮次、审核结果、复核记录

ai layer
  OCR/文档解析、模板识别、表格字段抽取、附件证据抽取、跨文件一致性校验、补正建议生成、规则草案生成
```

## 核心对象

- `ApprovalTask`：审批任务，包含任务说明、开放时间、输出要求和审批策略。
- `TemplateLibraryItem`：模板库条目，包括申请表、填写说明、示例材料、导出模板和审核意见模板。
- `TaskAsset`：任务文件资产，保存管理员上传的表格模板、规则文件、示例材料等原始文件，并提供下载地址。
- `FormFieldRule`：表格字段规则，定义字段含义、必填状态、格式要求、来源依据和 AI 推荐策略。
- `AttachmentRequirement`：附件要求，定义必交材料、文件类型、识别要点和缺失提示。
- `ReviewRule`：审核规则，覆盖完整性、格式、枚举、时间范围、跨文件一致性、签字盖章和人工复核触发条件。
- `ApplicationPackage`：申请材料包，包含已填写表格、附件材料、证明文件和提交版本。
- `RevisionRound`：补正轮次，记录每一轮提交的问题、建议、修复情况和系统结论。
- `ReviewPolicy`：审批策略，定义校准期样本数、错误率阈值、自动通过置信度、抽检比例和自动降级规则。
- `ReviewResult`：结构化审核结果，包含缺失项、字段错误、材料冲突、风险等级、建议和证据来源。
- `AdminReview`：管理员复核记录，保存最终决定、意见和抽检结果。

## 审批状态流

```text
draft
published
submitted
ai_reviewing
need_revision
resubmitted
ready_for_review
auto_approved
approved
rejected
archived
```

其中：

- `need_revision`：系统发现缺失项、字段错误或材料冲突，需要申请人补正。
- `ready_for_review`：系统判断材料包达到任务要求，但仍需进入复核或抽检。
- `auto_approved`：任务处于自动审批阶段，且该材料包低风险、高置信度、无规则冲突。
- `approved/rejected`：管理员最终裁决。

## 可信审批策略

每个审批任务可以配置独立的审批策略：

```json
{
  "mode": "calibration",
  "min_review_samples": 50,
  "max_error_rate": 0.03,
  "max_false_approve_rate": 0,
  "auto_approve_confidence": 0.92,
  "manual_review_confidence": 0.75,
  "sampling_rate": 0.1,
  "high_risk_manual_review": true
}
```

策略模式包括：

- `calibration`：校准期，AI 初审后全部进入管理员复核。
- `assisted_review`：辅助复核期，低风险样本快速确认，高风险样本详细复核。
- `auto_review`：自动审批期，低风险高置信度申请可自动通过，同时保留抽检。
- `suspended`：暂停自动审批，任务回到人工复核或辅助复核。

## 模板库

模板库是可选增强模块，服务于审批任务配置：

- 管理员上传标准申请表、填写说明、示例材料和导出模板。
- 管理员可让 AI 根据任务描述生成模板草案。
- AI 生成的模板必须经管理员确认后才能发布。
- 用户进入任务后下载当前任务绑定的正式模板。
- 系统审核时检查模板版本、标题、字段结构和必填字段，减少错填和错传。

## API 概览

- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/tasks`
- `POST /api/tasks`
- `GET /api/tasks/{task_id}`
- `GET /api/templates`
- `POST /api/templates`
- `POST /api/tasks/{task_id}/submissions`
- `POST /api/submissions/{submission_id}/run-review`
- `GET /api/submissions/{submission_id}/revision-rounds`
- `POST /api/submissions/{submission_id}/admin-review`
- `GET /api/dashboard/admin`
- `GET /api/dashboard/student`
- `POST /api/ai/template-draft`
- `POST /api/ai/rule-draft`

## 技术栈

- Frontend：React、TypeScript、Vite、Ant Design
- Backend：FastAPI、SQLAlchemy、Pydantic
- Database：PostgreSQL
- Document Parsing：PDF、Word、Excel、图片 OCR
- AI：OpenAI-compatible LLM，用于文档理解、结构化抽取、规则草案和补正建议生成

## 启动

本地版本不依赖外部模型即可跑通核心业务闭环。后端会使用 `.env` 中的 `DATABASE_URL` 连接数据库，启动时自动建表，并在空库中写入默认账号和示例审批任务，适合先验证审批任务、模板库、材料包提交、AI 初审、补正轮次和复核流程。

```bash
docker compose up -d
```

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

前端默认地址：`http://localhost:5173`

后端默认地址：`http://localhost:8000`

后端默认允许 `http://localhost:5173` 和 `http://127.0.0.1:5173` 访问。前端 API 默认连接 `http://localhost:8000/api`，如需改地址，可在前端环境变量中设置 `VITE_API_BASE_URL`。

## 默认账号

- 管理员：`admin@campus.local` / `admin123`
- 申请人：`student@campus.local` / `student123`

## 本地演示路径

1. 使用管理员账号登录，查看审批任务、模板库、补正/复核队列和自动通过统计。
2. 在“审批配置”中新建审批任务，系统会同步生成字段规则、附件要求、模板草案和审批策略。
3. 在任务配置中逐项配置表格字段、附件要求、审核规则，并上传表格模板和规则文件。
4. 在“模板库”中新增 AI 模板草案，确认模板可被任务复用和用户下载。
5. 使用申请人账号登录，在“材料包提交”中选择任务、填写字段、选择模板版本并上传材料。
6. 点击“提交并初审”，系统会调用后端生成结构化审核结果。
7. 若材料存在问题，系统返回模板错误、缺失材料、字段缺失、补正建议和证据来源。
8. 在“补正意见”查看最新 AI 初审结果和补正轮次。
9. 申请人可从工作台查看 AI 意见，并按意见修改后重新提交。
10. 管理员在“复核队列”中可查看提交详情、用户填写字段、上传材料、AI 审批结果和补正轮次，并可重新触发 AI 初审、人工通过或驳回。

## 已实现闭环

- 统一登录与角色分流。
- 管理员工作台与申请人工作台。
- 审批任务创建。
- 任务级表格模板上传。
- 任务级规则文件上传。
- 任务文件持久化保存与下载。
- 管理员查看任务详情并下载已上传模板和规则文件。
- 申请人查看任务完整配置并下载任务模板和规则文件。
- 字段级填写规则配置。
- 附件材料要求配置。
- 审核规则配置。
- 模板库查询与新增。
- 申请材料包提交。
- 申请材料包重新提交。
- AI 初审结果生成。
- 管理员查看用户填写字段和上传材料。
- 管理员查看 AI 审批意见和补正轮次。
- 申请人查看 AI 审批意见。
- 模板版本检查。
- 必填字段与附件缺失检查。
- 补正建议生成。
- 补正轮次记录。
- 自动审批/人工复核路由。
- 管理员通过与驳回。
- API 测试覆盖核心流程。
- 业务数据通过 SQLAlchemy 写入数据库，不再使用内存存储。

## 设计原则

- 通用能力由任务配置驱动，具体审批场景由管理员定义。
- AI 负责理解、抽取、比对和建议，关键结论必须结构化并可追溯。
- 系统不盲目自动审批，自动化能力由任务历史表现、错误率、置信度和风险等级共同控制。
- 表格与附件同等重要，审核对象是完整申请材料包。
- 用户端反馈必须可操作，管理员端复核必须有证据链和风险分级。
