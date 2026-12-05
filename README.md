# 京东云百里 RE-CP-03 · OpenWrt 固件

面向主路由 192.168.100.1 的分区布局。从 OpenWrt 官方 tag 编译，保留百里原有校准分区，使用上游 mt76 和联发科 PPE/WED 驱动栈。

| CI 目标 | OpenWrt 版本 | Filogic 内核 | 包管理 |
|---|---|---|---|
| `24.10` | 24.10.8 | 6.6.144 | opkg |
| `stable` | 25.12.6 | 6.12.112 | apk |

版本以 2026-12-05 官方发布目录为基准。更新时修改 [versions.tsv](versions.tsv) 中的 tag 和实际提交号，同步替换对应构建线的 feed 锁定文件，内容取自该发行版的 `feeds.buildinfo`。

## 设备基线

- 设备为京东云百里 RE-CP-03（MT7986A，`mediatek/filogic`，`aarch64_cortex-a53`）。
- 主路由当前由 U-Boot 启动 `kernel` 分区里的 LZMA FIT（默认配置 `config-1`，内核加载地址和入口均为 `0x48000000`），并从 `rootfs` 分区挂载 SquashFS。以 512 字节扇区计，`kernel` 起点为 131072、长度为 131072，`rootfs` 起点为 262144、长度为 1228800。
- 该基线的现用路由在独立 ext4 分区上挂载 `/overlay`。新固件使用 OpenWrt 默认的 overlay 初始化方式，旧 ext4 分区的配置迁移与复用需要单独验证。
- 自定义设备 ID 是 `jdcloud,re-cp-03-split`。OpenWrt 标准百里镜像采用 `production` 分区，与本项目的 split 镜像走不同升级流程。
- Wi-Fi 改为 OpenWrt 官方的 `mt7915e/mt76`，保留 factory EEPROM 与 MAC 读取逻辑。厂商 `mt_wifi` 的无线设置应重新录入。内置上游加速驱动，是否启用卸载、代理分流能否正确运行和 WED 的表现均需在实机上测试。

## 内置功能

从主路由选取了 LuCI、AdGuard Home、SmartDNS、Xray、透明代理所需 nft 内核模块、Wake-on-LAN、DDNS、用量统计和网络诊断工具。具体见 [profiles/packages.txt](profiles/packages.txt)。

PassWall、OpenClash 的 LuCI 界面及其节点配置，以及现有 DHCP、DNS、Wi-Fi、代理规则均需按目标版本重新配置。项目只使用官方软件源，没有从路由导出密码、账号、节点和证书。

## 构建

GitHub Actions 的 **OpenWrt firmware** 工作流会在 GitHub 上分别构建两个版本。推送 `main`、提交 PR 或手动运行工作流均可触发。每个版本有自己的产物，其中包括镜像、校验值、设备元数据及软件包清单。

也可在普通用户的 Linux 或 WSL 2 下运行，构建目录放在支持 Unix 文件权限的 Linux 文件系统。Ubuntu 24.04 的依赖列表见 [CI 工作流](.github/workflows/firmware.yml)。在 Windows 挂载的 E 盘里可以编辑本仓库，OpenWrt 源码工作目录仍需使用 ext4 等 Linux 文件系统。

```bash
bash scripts/build.sh 24.10
bash scripts/build.sh stable
```

可用第二个参数指定 Linux 源码工作目录，或者设置 `JOBS` 指定编译并行数。成品写入 `out/<tag>/`。如需只核对板型移植与选包配置，可用 `scripts/prepare.sh` 或 `scripts/configure.sh`，参数格式相同。

## 首次部署

**现有 PadavanOnly/ImmortalWrt 的 LuCI 不应直接刷本项目的 split 镜像，也不要强制刷写。** 新旧固件的设备 ID、升级函数和 overlay 策略不同。特别是当前路由的可写层可能已更新了系统升级脚本，不能用 LuCI 是否接受某个镜像来判定分区写入安全。

首次部署先备份配置和启动关键分区，并准备串口或 U-Boot 恢复通道。使用 CI 附带的 recovery FIT 从 RAM 启动测试，确认端口、Wi-Fi、管理连接和 overlay 行为，再制定写入方案。定制镜像运行后，常规 sysupgrade 路径独立核对板型、分区标签、偏移与镜像内容，只使用 split 布局的 kernel/rootfs。CI 校验的是镜像结构，不代替真机启动和升级验证。
