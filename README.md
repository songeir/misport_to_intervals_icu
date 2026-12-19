# MiSync

将中国大陆区小米运动健康的每日健康数据和运动记录同步到 Intervals.icu。手机需先把手表记录同步到小米云。GitHub Actions 和 Docker 任选一种，避免重复运行。建议可以直接github fork该项目，然后按照下方配置actions配置，即可运行action来同步数据。

## GitHub Actions

1. 建议将源码复制到自己的私有仓库，检查工作流和依赖后，在该仓库 Settings → Secrets and variables → Actions → Secrets 添加三个 Repository secrets。不要填到 Variables、代码、日志或工作流运行参数里。

   | Secret | 内容 |
   |---|---|
   | MI_USER_ID | 小米数字 userId |
   | MI_PASS_TOKEN | 小米 passToken，失效后需替换 |
   | INTERVALS_API_KEY | Intervals.icu 设置页的 API Key |

   从 NAS 迁移时，可以自行在原数据目录 settings.json 查看对应的 MI_USER_ID、MI_PASS_TOKEN 和 INTERVALS_KEY。只复制各自的值，第三项在 GitHub 使用上表名称。无需小米密码。
2. 每小时第 17 分尝试正式同步。配齐凭据即可生效。手动在 Actions → MiSync → Run workflow 选择 sync 正式写入（默认）、test 离线自测或 password 单次密码验证。仅默认分支运行。days 可指定含今天的最近 1–31 天，北京时间。
3. 以下 Repository variables 均可省略。SKIP_CYCLING 默认 true，跳过室内和户外骑行。SYNC_WELLNESS 与 SYNC_ACTIVITIES 默认 true，可单独设为 false。SYNC_DAYS 默认 3。
4. 同步每日健康可能覆盖同日同名指标。每次运行使用临时目录，同步脚本仅报告完成或简要错误，不输出运动项目、数量或心率，不保存 FIT 或数据库到 Actions 缓存。

## 更新小米授权

如果同步正常，无需定期更换 passToken。它没有已确认的固定有效期。登录失败时先排除网络故障，再按下面的步骤操作。不要把密码、二维码、令牌或完整登录响应发到聊天或 Issue。

### 方法一 · 从小米官网登录

1. 在自己电脑的浏览器中打开 [小米账号](https://id.mi.com/)，登录并完成验证。
2. 在同一浏览器打开 [小米运动健康登录接口](https://account.xiaomi.com/pass/serviceLogin?_json=true&sid=miothealth)。如果显示 JSON，只取 `passToken` 字段的值，不复制引号。该非官方用法依赖登录状态，可能只返回登录提示或错误码，此时改用下面的扫码工具。
3. 打开 自己仓库中的 Settings → Secrets and variables → Actions，选择 MI_PASS_TOKEN 右侧的编辑按钮，粘贴并保存。同一账号通常不需要修改 MI_USER_ID。Fork 用户请进入自己的仓库，切勿把凭据提交给上游。
4. 在 自己仓库的 Actions → MiSync 点 Run workflow，选 sync 正式同步。检查日志是否显示 `MiSync completed.`，随后清理剪贴板和历史。

### 可选 · 账号密码登录（实验性）

保留现有 MI_USER_ID，在仓库 Secrets 新建 MI_PASSWORD。不要把密码写到 Variables、工作流输入框或文件中。选择 password 手动运行一次，只验证小米登录和国区数据读取，不接触 Intervals、不更新 Secrets。验证码、短信或设备确认会阻止无人值守登录，程序不会重试或绕过验证。

仅当单次检查成功且希望每次都用密码登录时，在 Settings → Secrets and variables → Actions → Variables 中把 MI_LOGIN 设为 password。每个定时任务会发起一次新登录，可能触发风控。删除该变量或设为 token 即恢复默认 passToken 模式。无需密码登录时可删除 MI_PASSWORD。请只在自己信任的私有仓库配置凭据。

## 心率精度与活动补写

每次同步都会检查所选日期内的活动。日期只决定查询范围，不按活动新旧决定是否补写。

- 新活动优先使用小米云端运动明细文件。目前支持自由训练格式（proto_type 8，版本 3–5，实际验证过版本 5 的室内健身）。只读取心率，不下载 GPS。没有兼容文件时使用同期全天采样，间隔可能为一分钟或更长。少于两个有效点时只上传摘要。设备无读数的秒数不做插值。
- 如果远端唯一匹配的记录为 MiSync 创建的手动摘要，外部编号、开始时间、时长和类型均匹配，且没有任何数据流，则在原活动上补写心率并逐点回读验证。Intervals 可能用邻近读数填充起止两个空值，并重新计算均值。该功能取决于 [Intervals 账号的流上传权限](https://forum.intervals.icu/t/download-and-upload-activity-streams-csv/114377)。
- 已有心率或其他数据流、同秒的其他来源、多个匹配结果均保留，不替换或删除。相同活动跨设备开始时间不同，仍可能重复。已在 Intervals 删除的活动，在回溯期内可以重新同步。
- 运动明细文件格式参考 [mi-band](https://github.com/iatsiuk/mi-band) 和 [mifit](https://github.com/Jenwein/mifit)，非官方接口可能变化。

