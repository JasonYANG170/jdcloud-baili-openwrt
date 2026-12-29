# 京东云百里 RE-CP-03 · Linux 6.12.121 与 MTWiFi 7.6.6.1

本分支针对京东云百里 MT7986A、AX6000、旧版 U-Boot 及分离式 eMMC 布局。原有的 [OpenWrt 24.10 和 25.12 官方源码构建](https://github.com/JasonYANG170/jdcloud-baili-openwrt/tree/main) 仍在 main 分支。

**请勿用现有固件直接强刷。** 本分支针对 `jdcloud,re-cp-03-legacy`，现用 6.6 设备可能仍上报 `jdcloud,re-cp-03`。这两个标识在 6.12 源码中对应不同的存储布局。验证产物不会操作真机。首次迁移前需备有串口或 U-Boot 恢复路径，并确认引导器、校准数据与升级检查兼容。

首次启动默认关闭双频无线。通过 2.5G 口或 lan2 到 lan4 有线管理，先设置管理员密码和无线密码。系统在启动时只读提取本机 eMMC 的 factory 分区前 4096 字节作为无线校准数据。先用 `dmesg | grep Baili` 确认出现 `local factory Wi-Fi calibration ready` 再启用 Wi-Fi。

## 构建版本

- 基于 [PadavanOnly 的 ImmortalWrt 25.12 分支](https://github.com/padavanonly/immortalwrt-mt798x-mtwifi/tree/130415699a8ae9e885f3dcdf637d9a464b251067)，构建目标为 `mediatek/filogic` 下的 `jdcloud_re-cp-03-legacy`。
- 使用原仓库的 MT7986 配置导入脚本，选用 mt_wifi、WARP、PPE 队列管理及 SMP 工具。该分支的加速实现与旧版 HNAT、TurboACC-MTK 有差异，不混装旧内核的模块。
- 默认 WAN 为 lan1，LAN 为 eth1（2.5G）、lan2、lan3、lan4。没有内置宽带账号、DNS 分流配置、代理订阅、设备私钥、Wi-Fi 密码或推送令牌。
- 修复 AP 上下行 MU-MIMO 开关被配置脚本固定写入 0 的问题。两个选项默认关闭，可按 SSID 配置。开启下行前需先打开对应射频的波束赋形。吞吐表现仍需多终端实测。

## 软件

[基础选包](profiles/mtk-packages.txt) 包括中文 LuCI、SmartDNS、AdGuard Home、PassWall、OpenClash、HomeProxy、Samba、Tailscale、微信推送、流量统计、终端、测速和存储工具。[附加应用](scripts/mtk-apps.py) 包括 Aurora 主题及设置、网络唤醒、磁盘扩容和网络测速。导入应用时不复制旧配置。旧版集客 AC、旧访问控制界面及未使用的部分代理协议插件未纳入，IP 访问控制可使用 LuCI 防火墙。Tailscale 使用社区管理界面。

Xray 26.12.22、Hysteria 2.14.1 与 OpenClash Smart alpha-smart-gdaf3ad0 使用[校验过 SHA-256 的 ARM64 发布文件](scripts/mtk-binaries.py)。[构建脚本](scripts/mtk-prepare.sh) 单独固定 PassWall 26.12.26，其余包使用[锁定的 feeds](profiles/mtk-feeds.conf)。自定义服务 home-split-dns、passwall-home-ports 和依赖本地密钥的规则需在私有环境重新适配。选包清单仅表示构建请求，实际内容以生成的 manifest 和镜像为准。

## 获取与验证

向本分支推送构建相关更改后，在 [GitHub Actions](https://github.com/JasonYANG170/jdcloud-baili-openwrt/actions/workflows/mtwifi.yml) 查看结果。工作流先上传选包报告，最终镜像通过 [完整性检查](scripts/check-mtk.py) 后才上传固件包。解压固件包后在目录中运行 `sha256sum -c SHA256SUMS`。

| 存储对象 | 预期布局 |
| --- | --- |
| kernel | eMMC p5，起始 64 MiB，长度 64 MiB，FIT |
| rootfs | eMMC p6，起始 128 MiB，长度 600 MiB，SquashFS |
| 旧 overlay | eMMC p7，独立 ext4，不能直接套用旧系统的可写层 |

优先从 RAM 临时引导 initramfs，核对串口、端口映射、双频 Wi-Fi 和校准信息。升级包中的 kernel、rootfs 仅对应上述分区。不要刷写其他机型的 GPT、preloader 或 FIP，也不要将旧版内核模块和全部 overlay 恢复到新系统。
