# API 设计

## 认证

- `POST /api/auth/register`：注册账号。
- `POST /api/auth/login`：统一登录，返回用户角色。

## 审批任务

- `GET /api/tasks`：获取审批任务列表。
- `POST /api/tasks`：创建审批任务。
- `GET /api/tasks/{task_id}`：获取审批任务详情。

任务配置包含：

- 表格模板
- 附件要求
- 字段规则
- 审核规则
- AI 辅助能力
- 审批策略

## 模板库

- `GET /api/templates`：获取模板库条目。
- `POST /api/templates`：创建模板库条目。

模板来源包括：

- 管理员上传
- AI 生成草案
- 历史任务复制

模板发布前必须由管理员确认。

## 申请材料包

- `POST /api/tasks/{task_id}/submissions`：申请人提交材料包。
- `POST /api/submissions/{submission_id}/run-review`：执行 AI 初审与规则校验。
- `GET /api/submissions/{submission_id}/revision-rounds`：查看补正轮次。

审核结果返回：

- 当前状态
- 风险等级
- 审批路由
- 缺失字段
- 缺失附件
- 模板错误
- 跨文件不一致项
- 补正建议
- 证据来源
- 置信度

## 复核与审批

- `POST /api/submissions/{submission_id}/admin-review`：管理员复核、抽检或最终裁决。

## 工作台

- `GET /api/dashboard/admin`：管理员工作台数据。
- `GET /api/dashboard/student`：申请人工作台数据。

## AI 辅助配置

- `POST /api/ai/template-draft`：根据任务目标和字段描述生成模板草案。
- `POST /api/ai/rule-draft`：根据自然语言规则生成结构化规则草案。
