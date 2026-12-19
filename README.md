# MiSync

国区小米运动健康 → Intervals.icu，供单人 NAS 使用。手机仍需把数据同步到小米云。
默认仅预览，每小时检查最近 3 个北京时间自然日。没有对外监听端口。

## 首次部署

NAS 需要 Git、Docker Compose v2 和访问 GitHub、Docker Hub、PyPI、小米及 Intervals.icu 的网络。
在仓库 Settings → Deploy keys 添加 NAS 专用 SSH 公钥，保持只读。私钥留在 NAS。

```sh
git clone git@github.com:songeir/misync.git
cd misync
umask 077
cp config.example .env
chmod 600 .env
vi .env
docker compose build
docker compose run --rm misync --once --days 7
```

仅在 NAS 本地填写 .env。MI_USER_ID 和 MI_PASS_TOKEN 对应本人小米账号 userId 和 passToken，见[国区适配器说明](https://github.com/ShawnDiego/HealthMi/tree/551ab4ef249dd1dc475161f9b4474e245c25b586/tools/mi-fitness-mcp-cn)。该接口非官方，凭据过期需重新授权。INTERVALS_KEY 来自 [Intervals 设置](https://intervals.icu/settings)。敏感值保留单引号，不要放进仓库、聊天或截图。NAS 管理员可读取容器环境变量。

确认预览后把 DRY_RUN 改成 false，再执行 docker compose up -d。用 docker compose logs --tail 50 查看状态。修改 .env 后执行 docker compose up -d --force-recreate。

- SYNC_CYCLING=false 单独禁用骑行，包括室内、室外和虚拟骑行。未知名称和数字编码一律跳过。码表原有记录不改动。开关同样适用于补录。
- SYNC_ACTIVITIES=false 可关闭所有运动上传。开启时仅导入白名单运动摘要，无轨迹或心率曲线。按开始秒检查远端和本机 SQLite，时间有偏差的其他来源可能重复。
- 每日健康写入步数、静息心率、最长非小睡的实际睡眠秒数及可用评分。骑行日照常写入。相同日期同名指标可能被覆盖。暂不写 HRV。预览只显示健康天数和运动处理结果。
- 补录最近 1–31 天可用 docker compose stop misync 后执行 docker compose run --rm misync --once --days 31，再 docker compose up -d。不要并发运行。备份 .env 和 data/，不要提交。

## 更新

在仓库目录运行 sh update.sh，快进拉取后重新构建并启动。可在 NAS 计划任务中定期执行，建议先审查变更。容器内不挂载 SSH 密钥。首次构建和代码更新都会运行离线测试。接口说明见 [Intervals API](https://forum.intervals.icu/t/intervals-icu-api-integration-cookbook/80090)。
