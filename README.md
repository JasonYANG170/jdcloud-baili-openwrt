# 京东云百里 RE-CP-03 · Linux 6.12.121 与 MTWiFi 7.6.6.1

本分支用两套独立的编译配置支持同一个型号的两种 eMMC 布局。原有的 [OpenWrt 24.10 和 25.12 官方源码构建](https://github.com/JasonYANG170/jdcloud-baili-openwrt/tree/main) 保留在 main 分支。

**请先核对分区。两台设备可能都显示 `jdcloud,re-cp-03`，升级文件不能混用。** 路由器上可以运行下面的只读命令查看扇区位置、长度和分区名。

```sh
cat /tmp/sysinfo/board_name
for part in /sys/class/block/mmcblk0p[24567]; do
    printf '%s ' "${part##*/}"
    cat "$part/start" "$part/size" | tr '\n' ' '
    grep '^PARTNAME=' "$part/uevent" || echo
done
cat /proc/mounts | grep ' /overlay '
```

| 构建 | 启动盘布局 | 升级文件 | 不写入的分区 |
| --- | --- | --- | --- |
| `split` | p5 为 kernel（64 MiB），p6 为 rootfs（600 MiB） | `*-jdcloud_re-cp-03-legacy-squashfs-sysupgrade.bin` | p1 至 p4 和原独立 p7 |
| `production` | p4 为 recovery（32 MiB），p5 为 production（300 MiB），根文件系统为 /dev/fit0 | `*-jdcloud_re-cp-03-squashfs-sysupgrade.itb` | p1 至 p4、原独立 p6、p7 和 p128 |

两套升级包均不包含引导程序或 GPT。主板校准分区是 p2，起始扇区 9216，长度 4096 个扇区。系统启动时从这里只读提取前 4096 字节作为本机无线校准数据。校准数据没有打入发布包。

## 迁移注意事项

- 从旧版迁移前，保存配置、恢复镜像并确认可以通过有线和 U-Boot 救援。切勿强刷。使用 `sysupgrade -T -n` 加上完整文件路径做测试。测试不会检查第二阶段最终调用哪种写盘代码，也不能证明新系统实机可启动。
- 旧版分离布局需要能识别 `jdcloud_re-cp-03-legacy` 的 TAR 校验和对应的 eMMC 升级逻辑。如果现有系统把该板型交给 `fit_do_upgrade`，但设备树中没有 `chosen/rootdisk`，必须先修复旧系统的升级分发逻辑。仅修改板名、忽略错误或勾选强制升级均不安全。
- `split` 额外提供的 `*-initramfs-kernel.bin` 只用于 RAM 引导测试。不可上传到 LuCI 作为升级文件，也不可写入副路由的 32 MiB 恢复分区。完整 RAM 包可能超过 32 MiB，默认载入地址和内核解压区可能重叠。没有确认内存范围时不要尝试 RAM 启动。
- 从 6.6 与 opkg 跨版本升级到此版本，尤其从 mt76 转为 MTWiFi 时，建议不保留配置。不要恢复整个旧 overlay。原独立 ext4 分区不自动接管新系统的可写层。
- 请单台有线设置。WAN 为 lan1，LAN 为 eth1（2.5G）、lan2、lan3 和 lan4。默认双频无线关闭。先设置管理员和无线密码，用 `dmesg | grep Baili` 确认出现 `local factory Wi-Fi calibration ready` 再启用 Wi-Fi。使用无线中继的设备要重新关联上级网络和 WAN，不能沿用 mt76 的 phy1-sta0 接口名。

## 版本与软件

- 基于 [PadavanOnly 的 ImmortalWrt 25.12 源码](https://github.com/padavanonly/immortalwrt-mt798x-mtwifi/tree/130415699a8ae9e885f3dcdf637d9a464b251067)，目标为 `mediatek/filogic`。两个构建均使用上游 MT7986 AX6000 的驱动配置。生产分区版显式使用 `root=/dev/fit0`，分离版使用 `root=PARTLABEL=rootfs`。
- 集成 mt_wifi、WARP、PPE 队列管理和 SMP 工具。旧版 HNAT、TurboACC-MTK 与新内核实现不同。新增 WARP 开关位于主射频的高级设置，默认关闭，适用于双频。启用前后应分别验证实际分流、网络和吞吐。
- 修复 AP 上下行 MU-MIMO 开关被配置脚本固定写入 0 的问题。两个选项默认关闭，可按 SSID 配置。下行还需要射频的波束赋形。吞吐和兼容性需要多终端实测。
- [选包清单](profiles/mtk-packages.txt) 包括中文 LuCI、SmartDNS、AdGuard Home、PassWall、OpenClash、HomeProxy、Samba、Tailscale、微信推送、流量统计、终端、测速和磁盘管理等。[附加应用](scripts/mtk-apps.py) 包括 Aurora 主题及设置、网络唤醒、扩容和测速。测速后端使用 iperf3 和 LibreSpeed，Tailscale 使用社区界面。旧集客 AC、旧访问控制界面、自动在线换固件和部分闲置协议插件未纳入。
- Xray 26.12.22、Hysteria 2.14.1 与 OpenClash Smart alpha-smart-gdaf3ad0 使用[校验过 SHA-256 的 ARM64 发布文件](scripts/mtk-binaries.py)。[构建脚本](scripts/mtk-prepare.sh) 单独固定 PassWall 26.12.26，其余包使用[锁定的 feeds](profiles/mtk-feeds.conf)。实际内容以产物 manifest 和镜像为准。
- 不内置宽带账号、Wi-Fi 密码、DNS 分流配置、代理节点、设备私钥或推送令牌。依赖家庭环境的私有脚本需要单独适配。

## 获取与校验

向本分支推送构建相关更改后，在 [GitHub Actions](https://github.com/JasonYANG170/jdcloud-baili-openwrt/actions/workflows/mtwifi.yml) 查看结果。两个任务分别上传选包日志，只有通过 [镜像检查](scripts/check-mtk.py) 和 [FIT 内容检查](scripts/baili_fit.py) 的固件才上传为独立产物。下载后解压到独立目录，在该目录内运行 `sha256sum -c SHA256SUMS`。这些校验覆盖文件完整性、架构、内核、设备树和分区格式，不代替实机启动和网络测试。
