# MiSync

通过 GitHub Actions 将中国大陆区小米运动健康的运动记录和每日健康数据同步到 [Intervals.icu](https://intervals.icu/)。默认每小时检查最近 3 天。由于我这里会通过码表导入骑行数据，因此这个程序会跳过室内和户外骑行记录，避免与码表重复。如果不希望跳过骑行数据，可以单独设置SKIP_CYCLING变量为false。

## 1. 准备账号和密钥

先打开手机上的小米运动健康，确认手表记录已同步到小米云。

1. 在电脑浏览器登录[小米账号](https://id.mi.com/)，完成手机确认等验证。
2. 在同一浏览器打开[小米运动健康登录接口](https://account.xiaomi.com/pass/serviceLogin?_json=true&sid=miothealth)。若返回 JSON，复制 `userId` 和 `passToken` 的值，不含引号。如果返回值没有passToken，则可以按F12打开开发者工具。查看application（应用程序）里的cookie，将passToken复制出来。
3. 在 [Intervals.icu 设置](https://intervals.icu/settings)中生成或复制个人 API Key。

## 2. 配置自己的仓库

[Fork 本项目](https://github.com/songeir/misport_to_intervals_icu/fork)，后续操作都在自己的仓库中完成。先检查工作流与依赖，再打开 **Settings → Secrets and variables → Actions → Secrets**，点击 **New repository secret**，逐个添加以下三项。

| Secret | 填写内容 |
| --- | --- |
| `MI_USER_ID` | 小米数字账号 ID，即 `userId`，不要填手机号 |
| `MI_PASS_TOKEN` | 小米返回的 `passToken` |
| `INTERVALS_API_KEY` | Intervals.icu 个人 API Key |

请勿将凭据写入代码、Variables、运行参数或 Issue。保存后清理剪贴板和历史记录。

## 3. 启用并运行

1. 打开 **Actions**，按提示启用工作流。进入 **MiSync**，如果看到 **Enable workflow**，点击启用。[公开仓库的 Fork 默认关闭定时任务](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)。
2. 点击 **Run workflow**，使用默认分支。`days` 留空沿用仓库配置，也可输入 1–31，仅对这次运行生效。按北京时间计算，`1` 代表今天。
3. 点击 **Run workflow** 后会直接写入 Intervals.icu。打开运行记录，在 **Mi Fitness CN to Intervals** 步骤看到 `MiSync completed.` 表示任务完成。请到 Intervals.icu 查看具体数据，日志不显示运动数量或心率。

工作流计划在每小时第 17 分运行，实际开始时间可能延后。运动后想立即同步，可以在手机同步完成后再次手动运行。

## 可选设置

在 **Settings → Secrets and variables → Actions → Variables** 添加 Repository variables。不添加时使用以下默认值。

| Variable | 默认值 | 用途 |
| --- | --- | --- |
| `SYNC_DAYS` | `3` | 每次检查最近 1–31 天，含今天 |
| `SKIP_CYCLING` | `true` | 跳过室内、虚拟及户外骑行。改为 `false` 可同步骑行 |
| `SYNC_ACTIVITIES` | `true` | 同步已识别的运动记录 |
| `SYNC_WELLNESS` | `true` | 同步步数、静息心率、最长非小睡睡眠时长和可用的睡眠评分 |
| `MI_LOGIN` | `token` | 使用 passToken。可选 `password`，见下方说明 |

运动和每日健康至少开启一项。跳过骑行仍会同步当天的健康指标，可能覆盖 Intervals.icu 当天的同名指标。

## 常见问题

**登录失效怎么办？** 先检查网络和账号状态。重新按第 1 步登录小米，更新同一账号的 `MI_PASS_TOKEN`，然后手动运行。同步正常时无需定期更换。

**可以用密码吗？** 仅建议在自己信任的私有仓库使用。保留 `MI_USER_ID` 和 `INTERVALS_API_KEY`，在 Secrets 添加 `MI_PASSWORD`，在 Variables 将 `MI_LOGIN` 设为 `password`。每次运行都会重新登录。若小米要求验证码或设备确认，任务会停止。恢复时更新 `MI_PASS_TOKEN` 并将 `MI_LOGIN` 改回 `token`。

**为什么没有逐秒心率？** 优先读取小米运动文件，目前支持自由训练格式（proto_type 8，版本 3–5），已在版本 5 的室内健身记录中验证逐秒心率。其他格式会尝试使用同期全天心率，间隔可能为一分钟或更长。至少两个有效采样点时上传带心率的 FIT，否则只上传摘要。MiSync 不插值，不同步 GPS。格式参考 [mi-band](https://github.com/iatsiuk/mi-band) 和 [mifit](https://github.com/Jenwein/mifit)。

**重复运行会覆盖其他来源的活动吗？** 每次按外部编号或同秒开始时间查重。仅当唯一匹配的记录是 MiSync 创建的手动摘要，编号、开始时间、时长、类型均一致且没有数据流时，才尝试[补写心率](https://forum.intervals.icu/t/download-and-upload-activity-streams-csv/114377)。保留其他来源和已有数据流的记录，不删除活动。不同设备的开始时间有偏差时仍可能重复，回溯期内已删除的活动也可能再次导入。
