# VaultMind 应用介绍与使用指南

## 1. VaultMind 是什么

VaultMind 是一个面向链上资金操作的 AI 决策与风控控制台。当前版本围绕一条明确的演示路线开发：在 Ethereum Sepolia 测试网上，分析一笔小额 ETH 转账，检查余额、额度、网络、币种和接收地址，通过 KeeperHub 完成交易仿真，并在人工确认后执行链上转账。

它更像一个“受约束的资金操作员”，而不是一个可以自由调用钱包的聊天机器人。用户可以用自然语言描述目标，但最终能不能执行，由后端的固定规则决定。浏览器不接触 KeeperHub API Key、钱包私钥或助记词，也不负责交易签名。

当前版本支持：

- Ethereum Sepolia 测试网，Chain ID 为 `11155111`；
- 原生 ETH 转账；
- 两个固定候选金额：保守方案 `0.0001 ETH` 与进取方案 `0.0002 ETH`；
- KeeperHub REST 仿真；
- KeeperHub MCP 链上执行和状态查询；
- 决策、风险检查、仿真结果和执行状态的 SQLite 审计记录。

它暂不支持主网、ERC-20、DeFi 协议操作、多链路由或无人值守的自动交易。

## 2. 用户看到的界面

前端采用 React、TypeScript 和 Vite 开发，布局参考桌面工作台：

- 左侧是任务记录、服务状态和系统设置；
- 中间显示分析过程、决策摘要、仿真结果和交易回执；
- 右侧分为 Context、Decision、Execution、Audit 四个页签；
- 底部输入框用于填写资金操作目标，并根据当前状态显示下一步按钮。

按钮不是始终可用的。系统会按照“分析 → 仿真 → 审核 → 执行”的顺序逐步开放操作。缺少 KeeperHub 配置、风险检查未通过、仿真失败或实盘开关关闭时，界面会直接阻止链上执行并说明原因。

## 3. 系统如何实现

### 3.1 技术架构

```text
用户浏览器
    │
    │ 同源 HTTP 请求
    ▼
React + TypeScript 前端（Vite，端口 5173）
    │
    │ /health、/portfolio、/market、/agent/*、/audit
    ▼
FastAPI 后端（Python，端口 8000）
    ├── AgentService：生成受约束的演示决策
    ├── RiskEngine：执行确定性风险规则
    ├── KeeperHub REST：只做 simulate=true 的只读仿真
    ├── KeeperHub MCP：执行转账并查询状态
    └── SQLite：保存决策、风控、执行和审计证据
```

Vite 开发服务器把前端的相对 API 请求转发给 FastAPI，因此 KeeperHub 的地址和凭据始终留在后端。前端只接收经过整理的业务结果。

### 3.2 决策层

`AgentService` 接收三个输入：用户目标、演示投资组合和市场快照。

配置 `LLM_API_KEY` 后，后端会通过可配置的 LLM 接口请求 JSON 推荐。默认预设为 DeepSeek 的 `chat/completions` 接口，也可通过 `LLM_PROVIDER`、`LLM_API_STYLE`、`LLM_BASE_URL` 和 `LLM_MODEL` 切换到 OpenAI Responses 或其他兼容服务。模型只能在 `HOLD`、保守候选和进取候选之间选择并给出比较理由与置信度；网络、币种、两个候选金额和接收地址由服务器固定，模型不能修改。最终候选由用户在界面中选择。未配置 LLM Key 时，应用会明确显示并使用确定性的安全降级：

- 已配置接收地址时，默认推荐保守候选，同时展示 `0.0001 ETH` 与 `0.0002 ETH` 两个固定方案；
- 没有配置接收地址时，返回 `HOLD`，不产生执行请求。

这种设计让黑客松演示可以重复验证，也避免模型自由生成金额、网络或地址后直接进入执行阶段。即使以后接入模型，模型输出仍必须通过后面的固定风控规则。

### 3.3 风险引擎

风险引擎不会因为前一项通过就跳过后面的检查。每条规则都会运行并留下结果。目前包括：

1. 转账金额必须大于零；
2. 金额不能超过可用余额；
3. 金额不能超过总余额的 30%；
4. 转账后至少保留总余额的 20%；
5. 决策置信度不能低于 `0.70`；
6. 网络必须是 Sepolia `11155111`；
7. 币种必须是原生 ETH；
8. 接收地址必须与本地配置的白名单地址完全一致；
9. 可执行动作只能是允许的 `TRANSFER`。

只要一项失败，系统就返回 `blocked`。风险引擎使用代码规则，而不是让语言模型自己判断安全性。

### 3.4 KeeperHub 的两条通道

VaultMind 刻意把仿真和真实写入分开。

KeeperHub REST 只用于 dry-run。后端向 KeeperHub 的转账仿真接口发送 `simulate: true`，并检查返回值是否满足以下条件：仿真成功、不会回滚、接收地址和金额一致、发送地址有效、Gas 估算为正数，而且响应中不能出现执行 ID 或交易哈希。

KeeperHub MCP 是唯一允许链上写入的通道。后端启动时会发现并检查以下工具：

- `tools_documentation`
- `execute_transfer`
- `get_direct_execution_status`
- `list_integrations`
- `get_wallet_integration`

真实执行前，系统还会核对 KeeperHub 钱包地址与 REST 仿真返回的发送地址是否一致。通过后只调用一次 `execute_transfer`，再用 `get_direct_execution_status` 查询结果。

### 3.5 为什么不会自动重复转账

真实提交使用决策 ID 作为幂等依据。后端为每个决策加锁，并在调用 MCP 写入前，先在 SQLite 中原子地登记这次提交。这个登记不会随着服务重启消失。即使 MCP 返回超时或结果不确定，系统也不会自动重试这次写入。

这是资金系统里很重要的一条原则：状态查询可以继续，写入不能因为网络不稳定而盲目重放。遇到未知状态时，前端会把用户引导到 Audit 页签检查证据。

### 3.6 审计和数据保护

SQLite 数据库记录四类数据：

- Agent 生成的决策；
- 每条风险规则的结果；
- REST 仿真和 MCP 执行的标准化结果；
- 带时间戳和关联 ID 的审计事件。

写入数据库前，参数和响应会经过清理。API Key、Authorization 信息、私钥和助记词不应该进入前端、日志、数据库或 Git。交易哈希和区块浏览器链接属于公开链上信息，可以用于演示和核验。

## 4. 一次完整操作是怎样进行的

```text
填写目标
  ↓
生成决策
  ↓
执行全部风险检查
  ├── 未通过 → 阻止执行并显示原因
  └── 通过
       ↓
KeeperHub REST 仿真
  ├── 失败或数据不完整 → 停止
  └── 成功
       ↓
用户检查网络、金额、发送地址、接收地址和 Gas
       ↓
人工确认
       ↓
KeeperHub MCP execute_transfer（只提交一次）
       ↓
MCP 查询执行状态
       ↓
保存交易回执和审计记录
```

分析本身不会移动资金。REST 仿真也不会产生链上交易。只有当后端实盘开关开启、MCP 工具就绪、风险和仿真全部通过，并且用户在确认窗口中明确同意时，才有可能发生 Sepolia 测试币转账。

## 5. 使用教程

### 5.1 首次使用前

电脑需要安装 Python 3.11 或更高版本、Node.js 和 npm。项目的 `backend/.env` 需要配置 KeeperHub API Key、Sepolia 接收地址和 KeeperHub 服务地址。

接收地址可以填写你自己控制的 MetaMask Sepolia 账户地址。它只是收款地址，不需要把 MetaMask 私钥或助记词填入 VaultMind。

### 5.2 一键启动

在项目根目录双击：

```text
启动 VaultMind.cmd
```

启动器会检查 Python、Node.js、npm 和 `backend/.env`。如果前端依赖尚未安装，它会执行一次 `npm ci`。随后启动 FastAPI 和 Vite，并打开：

```text
http://127.0.0.1:5173/
```

一键启动器会强制设置 `KEEPERHUB_LIVE_ENABLED=false`。这是默认安全模式，可以查看数据、分析决策和进行 REST 仿真，但不能提交真实的 Sepolia 交易。

### 5.3 在界面中操作

1. 查看左侧状态，确认 `REST simulation ready` 和 `MCP ready`。如果只做仿真，至少要保证 REST 可用。
2. 在底部输入目标，例如：`保留足够余额，并验证一笔小额 Sepolia ETH 转账。`
3. 点击 Analyze。系统展示两个固定候选、AI 推荐标记、比较理由和各自风险检查。
4. 用户选择最终候选；可以接受 AI 推荐，也可以选择另一个通过风控的方案。
5. 风险通过后点击 Simulate。系统只对用户选中的候选调用 KeeperHub REST 进行只读仿真。
6. 在右侧 Execution 页签核对发送地址、接收地址、金额和 Gas 估算。
7. Audit 页签可以查看推荐、用户选择、风险、仿真和执行事件的时间线。

默认一键启动模式到仿真为止，不会转出测试 ETH。

### 5.4 受监督的 Sepolia 真实演示

真实演示会移动测试 ETH。操作前要确认：

- 网络是 Ethereum Sepolia `11155111`；
- 金额是用户最终选择的固定候选值：`0.0001 ETH` 或 `0.0002 ETH`；
- 接收地址完整无误；
- 仿真结果为成功，`wouldRevert=false`；
- KeeperHub 管理的钱包有足够的 Sepolia 测试 ETH；
- MCP 已发现所需工具。

真实演示时，先双击 `停止 VaultMind.cmd` 关闭安全模式，再双击 `启动 VaultMind 实盘演示.cmd`。启动窗口会说明风险，只有输入 `SEPOLIA` 才会启用实盘模式。进入界面后重新 Analyze 和 Simulate，打开确认窗口，检查完整信息后只点击一次 Execute via KeeperHub MCP。

演示结束后立即双击 `停止 VaultMind.cmd`。下次使用普通的 `启动 VaultMind.cmd` 时，系统会重新强制关闭实盘模式。不要在不清楚交易状态时再次提交；先查看 Audit 和 Sepolia Etherscan。

### 5.5 关闭应用

直接关闭浏览器只会关掉页面，前后端仍在后台运行。稍后还要继续使用时，这样做没有问题。

如果当天不再使用，双击：

```text
停止 VaultMind.cmd
```

停止器只结束由一键启动器记录的 Python 和 Node.js 进程，不会关闭占用相同端口的其他无关程序。运行日志保存在 `.vaultmind-runtime/logs/`，该目录不会提交到 Git。

## 6. 常见问题

### 页面打不开

先检查启动窗口是否报错。常见原因是没有安装 Python 或 Node.js、`backend/.env` 不存在，或者 8000、5173 端口已被其他程序占用。

### REST simulation unavailable

通常表示 KeeperHub API Key、Direct API URL 或接收地址配置不完整，也可能是 KeeperHub HTTP 请求失败。查看 `.vaultmind-runtime/logs/backend.err.log`，但不要把含有凭据的原始内容公开上传。

### MCP unavailable

后端没有发现完整的 KeeperHub MCP 工具集，或当前 KeeperHub 账户没有可用的钱包集成。此时可以继续查看界面，但不能执行真实交易。

### Live execution is disabled

这是一键启动器的正常状态，不是故障。默认模式就是为了安全地完成分析和仿真。如果需要进行真实 Sepolia 演示，应按上一节的受监督流程操作。

### 关闭浏览器后端口仍被占用

浏览器不是服务进程。双击 `停止 VaultMind.cmd` 后，8000 和 5173 端口才会被释放。

## 7. 当前版本的边界

VaultMind 目前是一套可验证的黑客松 MVP。演示投资组合余额和市场快照来自确定性数据，不代表实时资产；自动化测试使用模拟依赖，不能代替真实 KeeperHub 服务和链上结果；安全规则也只覆盖当前固定的 Sepolia ETH 转账路线。

如果继续开发，比较合理的顺序是先接入真实只读资产数据，再扩展策略配置、用户身份与权限和部署级监控。新增网络、币种或协议操作时，需要为每条路线单独建立白名单、仿真验证和审计规则，不能直接复用当前的单一路线假设。
