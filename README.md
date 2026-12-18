# Sentrix 开发规范 v1

把同一套开发规则交给每位同事的 Coding Agent。适用于 Sentrix 产品仓库，覆盖开发前的需求核对、模块边界、自测、建库影响、PR 和双回执。安装会在本地项目中放置可阅读的规范，不会提交代码、注册远端服务或启用收费任务。

## 交给你的开发 AI

先在产品项目中打开会话。把本仓库的链接连同下面这段话发给 AI。要求使用发布版本，禁止把本仓库覆盖到产品项目根目录。

> 请在产品工作区之外下载这个仓库的 v1.0.0 版本。阅读 sentrix-dev/SKILL.md，按“首次接入或更新”把规范安装到当前 Sentrix 产品仓库。保留原有项目规则和改动。校验后实际读完四份本地文件，报告分支、规范路径、可用的本地测试命令、PR 提交要求以及哪些动作需要负责人批准。仅接入，不提交、不推送、不启动收费任务。

开发任务开始时，可直接说明“请先读原项目规则和 .sentrix-dev/AGENTS.md，再完成以下需求”。支持命名 Skill 的工具也可将完整的 [sentrix-dev](sentrix-dev/) 目录放到工具的技能目录，之后用 `$sentrix-dev` 调用。**仅下载或安装到工具目录不会把规则放入产品仓库**，首次仍需执行接入步骤。

## 直接操作

需要 Git、Python 3.9+，不依赖第三方 Python 包。在下载的规范仓库根目录执行下列命令，把示例路径换成产品仓库的绝对路径。Windows 可使用已安装的 Python 启动器，路径有空格时保留引号。

```sh
REPO="/absolute/path/to/product"
python3 sentrix-dev/scripts/workspace.py plan --repo "$REPO"
python3 sentrix-dev/scripts/workspace.py install --repo "$REPO"
python3 sentrix-dev/scripts/workspace.py check --repo "$REPO"
```

完成后让 AI 读取产品已有规则、引导文件和以下四份工作区文档。点击可查阅源文件。

| 工作区路径 | 用途 |
|---|---|
| [`.sentrix-dev/AGENTS.md`](sentrix-dev/assets/AGENTS.md) | 从需求到提交的基本规则 |
| [`.sentrix-dev/references/development.md`](sentrix-dev/references/development.md) | 按本项目配置查找命令，核对模块、接口和测试 |
| [`.sentrix-dev/references/acceptance.md`](sentrix-dev/references/acceptance.md) | 判断建库影响，读懂双回执，定位未反馈原因 |
| [`.sentrix-dev/pull_request_template.md`](sentrix-dev/assets/pull_request_template.md) | 生成 PR 描述，保留项目自己的模板要求 |

## 更新、卸载和冲突

- 在明确选择的发布版上再次执行预览、安装和校验。版本一致时不重复追加规则。安装器会检查文件摘要，遇到手工修改时先保留并提示冲突。
- 已跟踪的根目录 `AGENTS.md` 保持原文，使用本地 `AGENTS.override.md` 引导 AI 先读原规则。仓库已经跟踪覆盖文件时保持该文件，按输出显式读取入口。没有已跟踪规则时使用本地引导文件。仅在本地 Git 排除列表登记安装内容。多工作树共享仓库排除列表，文件本身在当前工作区。
- 按需要执行 `python3 sentrix-dev/scripts/workspace.py uninstall --repo "$REPO"`。保留原下载目录以便执行卸载。若本地文件已有手工更改，先备份、比对，避免覆盖工作。
- 如果工具不会自动发现规则或会话已启动，直接让 AI 在该会话打开原有规则及上述文件。换工作区后需同步核对安装情况。

## 提交之后

新主线 PR 进入前置检查，按实际代码和受信库存确定复用或重建范围。前置失败先修复。前置通过后仍须负责人针对该轮指定金额并批准。子集评测和独立评审完成后另行批准合并，检查通过才由负责人手动合并。飞书仅传达回执，具体启用范围以项目公告和对应 PR 的实际状态为准。

## 本地验收

```sh
python3 -B -m unittest discover -s tests -v
```

安装脚本使用本地文件与 Git，不需要登录信息、模型密钥或生产权限。不要把项目源码、内部配置、测试数据或团队回执提交到本公开仓库。
