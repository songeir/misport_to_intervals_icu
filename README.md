# MiSync

将中国大陆区小米运动健康的每日健康数据和运动记录同步到 Intervals.icu。手机需先把手表记录同步到小米云。GitHub Actions 和 Docker 任选一种，避免重复运行。

## 更新小米授权

如果预览正常，无需定期更换 passToken。它没有已确认的固定有效期。登录失败时先排除网络故障，再按下面的步骤操作。不要把密码、二维码、令牌或完整登录响应发到聊天或 Issue。

### 方法一 · 从小米官网登录

1. 在自己电脑的浏览器中打开 [小米账号](https://id.mi.com/)，登录并完成验证。
2. 在同一浏览器打开 [小米运动健康登录接口](https://account.xiaomi.com/pass/serviceLogin?_json=true&sid=miothealth)。如果显示 JSON，只取 `passToken` 字段的值，不复制引号。该非官方用法依赖登录状态，可能只返回登录提示或错误码，此时改用下面的扫码工具。
3. 打开 [本仓库的 Actions Secrets](https://github.com/songeir/misync/settings/secrets/actions)，选择 MI_PASS_TOKEN 右侧的编辑按钮，粘贴并保存。同一账号通常不需要修改 MI_USER_ID。Fork 用户请进入自己的仓库，切勿把凭据提交给上游。
4. 在 [MiSync 工作流](https://github.com/songeir/misync/actions/workflows/sync.yml) 点 Run workflow，选 preview。检查日志是否显示健康记录天数和运动统计，随后清理剪贴板和历史。真实同步使用 sync。

### 方法二 · 在电脑上扫码

下载并解压仓库源码，安装包含 Tk 的 Python 3.11 或 3.12。在解压目录运行以下命令（Windows）。工具只在本机显示二维码，直接与小米通信，不启动 NAS 或网页服务。

```powershell
py -m pip install httpx==0.28.1
py renew.py
```

用手机小米账号扫一扫并确认。核对账号尾号后点击「复制 MI_PASS_TOKEN」，按上面的第 3、4 步更新。工具不会保存令牌或自动改 GitHub，剪贴板历史可能保存副本。二维码失效时关闭并重新运行。

### 可选 · 账号密码登录（实验性）

保留现有 MI_USER_ID，在仓库 Secrets 新建 MI_PASSWORD。不要把密码写到 Variables、工作流输入框或文件中。选择 password 手动运行一次，只验证小米登录和国区数据读取，不接触 Intervals、不更新 Secrets。验证码、短信或设备确认会阻止无人值守登录，程序不会重试或绕过验证。

仅当单次检查成功且希望每次都用密码登录时，在 Settings → Secrets and variables → Actions → Variables 中把 MI_LOGIN 设为 password。每个定时任务会发起一次新登录，可能触发风控。删除该变量或设为 token 即恢复默认 passToken 模式。无需密码登录时可删除 MI_PASSWORD。请只在自己信任的私有仓库配置凭据。

## 为什么旧活动仍只有平均心率

预览里的「含心率曲线」表示小米侧有可用采样。预览不写入，正式同步也会跳过已存在的旧摘要。新运动使用运动时间段内的全天心率，按原始时间戳生成 FIT。采样可能是分钟级，无法据此还原逐秒心率。不会自动删除或重建旧活动。

## GitHub Actions

1. 在仓库 Settings → Secrets and variables → Actions → Secrets 添加三个 Repository secrets。不要填到 Variables、代码、日志或工作流运行参数里。

   | Secret | 内容 |
   |---|---|
   | MI_USER_ID | 小米数字 userId |
   | MI_PASS_TOKEN | 小米 passToken，失效后需替换 |
   | INTERVALS_API_KEY | Intervals.icu 设置页的 API Key |

   从 NAS 迁移时，可以自行在原数据目录 settings.json 查看对应的 MI_USER_ID、MI_PASS_TOKEN 和 INTERVALS_KEY。只复制各自的值，第三项在 GitHub 使用上表名称。无需小米密码。
2. 每小时第 17 分尝试正式同步。配齐凭据即可生效。手动在 Actions → MiSync → Run workflow 选择 preview 只读预览、sync 正式写入或 test 离线自测。仅默认分支运行。days 可指定含今天的最近 1–31 天，北京时间。
3. 以下 Repository variables 均可省略。SKIP_CYCLING 默认 true，跳过室内和户外骑行。SYNC_WELLNESS 与 SYNC_ACTIVITIES 默认 true，可单独设为 false。SYNC_DAYS 默认 3。
4. 预览会验证 Intervals 读取权限并统计小米数据，不检查远端重复项。正式同步按外部编号或同秒开始时间查重，不删除活动。同步每日健康可能覆盖同日同名指标。运动按原采样间隔生成心率 FIT，少于两个点只传摘要。不会替换旧摘要。每次运行使用临时目录，日志只显示统计和错误类型，不保存 FIT 或数据库到 Actions 缓存。

## Docker Compose 安装

需要 Docker Compose v2，首次构建需访问 GitHub、Docker Hub 和 PyPI。私有仓库可使用只读 Deploy Key。

```sh
git clone https://github.com/songeir/misync.git
cd misync
cp config.example .env
# 编辑 .env，将 LAN_IP 改为 NAS 的局域网 IPv4 地址
docker compose up -d --build
docker compose logs --tail 20 misync
```

默认绑定 127.0.0.1，仅本机可用。用浏览器访问 https://你的局域网IP:18443/ 。服务首次启动在 data 生成自签名证书，确认目标地址及证书后再继续，勿直接暴露到公网。可在 NAS 上用 openssl x509 -in data/server.crt -noout -fingerprint -sha256 核对指纹。使用容器日志中的一次性激活码设置至少 12 位的独立管理密码，激活后旧码失效。管理会话有效期为 12 小时。升级旧版请先备份 data 和原配置，旧版 .env 中的账号不会自动导入。

## 配置与验证

1. 在电脑打开管理页，点击「扫码连接小米账号」，用手机的小米账号扫一扫并确认。二维码由小米提供，通常有效 5 分钟。NAS 会验证国区健康读取权限，成功后保存 userId 和 passToken。请勿分享二维码。登录失败可重新扫码，或展开备用表单手动填写。不同账号不会直接覆盖已有授权。参见[第三方适配器](https://github.com/ShawnDiego/HealthMi/tree/551ab4ef249dd1dc475161f9b4474e245c25b586/tools/mi-fitness-mcp-cn)。非官方接口可能变更，失效后需手动更新凭据。
2. 保存后验证小米登录，选择运动，执行立即预览。在任务日志里展开结果。预览只查询小米并检查本地上传记录，不查询远端重复活动。
3. 按需填写 [Intervals.icu API Key](https://intervals.icu/settings) 并验证读取权限。确认无误后再允许写入。每小时自动运行和正式写入相互独立。定时和手动均使用已保存的最近 1–31 天，按北京时间计算。重启时已启用的定时任务会先执行一次。
4. 运动记录按开始时间精确到秒去重，跨设备时间偏差仍可能重复。默认跳过所有骑行，关闭总开关后可以分别勾选户外和室内／虚拟骑行。设置同时适用于补录。未识别类型含数字编码一律跳过。新运动使用小米全天心率中落在运动起止时间内的采样，保留原始时间戳，不插值。数据可能仅为分钟级，也可能来自同账号其他设备。至少两点时上传 FIT，否则上传摘要。没有 GPS。立即预览后展开任务日志可下载 FIT，包括已同步的活动。旧摘要不会自动替换。每日健康包括步数、静息心率、最长非小睡的睡眠时长及可用评分，可能覆盖同日同名指标。骑行日仍可同步健康数据。

## 存储和更新

data/settings.json 中的服务凭据为本地明文，管理密码经 scrypt 加盐散列。保护 data、容器日志和备份，限制共享权限。不要提交 .env、data、日志或任何凭据。切换到不同使用者时使用全新的 data 目录以隔离历史记录。

使用标准 Git 克隆安装后，在仓库中运行 sh update.sh 快进更新并重建。Unraid Compose Manager 也可使用绝对构建路径和独立的持久化数据目录。仅复制文件安装时须单独配置 Git。项目自测使用 python -m unittest test_sync test_manager test_qr（需安装 httpx）。接口说明见 [Intervals.icu API](https://forum.intervals.icu/t/intervals-icu-api-integration-cookbook/80090)。
