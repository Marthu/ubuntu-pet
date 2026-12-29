# ubuntu-pet

住在 Ubuntu 桌面上的小猫：会散步、睡觉、趴在你的窗口上，也会提醒你休息和开会。

![预览](docs/preview.png)

完全离线运行，不收集数据，唯一的 Python 依赖是 PySide6。

## 安装

需要 Python 3.10 – 3.15、x86_64 架构和 X11 会话。主要在 Ubuntu 22.04（GNOME / X11）上测试。

```bash
git clone https://github.com/Marthu/ubuntu-pet.git
cd ubuntu-pet
python3 -m venv .venv          # 若报错，先 sudo apt install python3-venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

右键小猫或点击托盘图标打开菜单；开机自启在“偏好设置”里打开。

## 功能

| | |
|---|---|
| **互动** | 单击、双击、来回轻抚、拖拽；把文件拖给它会有反应（只看文件名，不读取也不修改文件） |
| **投喂** | 小鱼干、猫罐头；或端出一碗酸奶，自己拿勺子一口口喂 |
| **玩耍** | 甩出毛线球，小猫会追过去扑住 |
| **窗口** | 站在窗口顶边、扒在两侧、跟着窗口移动、在窗口间跳跃 |
| **模式** | 自由散步、追鼠标、靠近自动避让、原地休息 |
| **提醒** | 倒计时或定点提醒（可每天重复）、番茄钟（25+5 / 50+10）、定时休息提醒；小猫隐藏时改发系统通知 |
| **养成** | 饱食、精力、亲密度。饿了会说，累了睡得更快，不会生病或死亡 |
| **不打扰** | 全屏时自动隐藏、透明度、鼠标穿透 |
| **外观** | 写实金渐层、像素橘猫，支持自定义；三档大小 |

几个不太明显的用法：

- 喂酸奶：在“投喂零食”里选“酸奶”，按住勺子在碗里划一下㧟起酸奶，再送到小猫嘴边。碗可以拖动，右键点碗或勺子收起。

  ![喂酸奶](docs/yogurt.png)

- 玩毛线球：在“快捷动作”里选“玩毛线球”，按住球甩出去。球会弹跳、撞墙反弹；小猫站在窗口顶边时，球也只在这条边上滚。右键点球收起。
- 打开“松手后落到底部”后，可以把小猫甩出去，它会撞墙反弹，也能落在窗口上。
- 开了鼠标穿透后点不到小猫，从托盘关闭即可；或者再运行一次 `./run.sh`，穿透会自动解除。
- 音效默认关闭，在“偏好设置”里打开。

## 自定义外观

在 `~/.local/share/desktop_pet/skins/` 下新建一个文件夹，放入 PNG 和 `animations.json`，重启后出现在“外观”菜单里。最简单的办法是复制 [`assets/cat`](assets/cat) 再改图。

```json
{
  "name": "我的猫",
  "frame_size": 32,
  "animations": {
    "idle": {"file": "idle.png", "fps": 3},
    "walk": {"file": "walk.png", "fps": 8}
  }
}
```

- 每张 PNG 是横向排列的正方形帧，边长为 `frame_size`，角色朝右、脚底贴着画面下沿。
- 动作有 `idle` `walk` `sleep` `react` `drag` `fall` `jump` `cling`。只有 `idle` 必需，缺少的会用它代替。
- 可选字段：`base_size`（显示边长 = 它 × 大小档位 2/3/4，默认等于 `frame_size`）、`smooth`（高清图设为 `true`）、`drag_anchor_y`（拖拽时抓握点的高度比例）、`cling_seam_x`（扒窗时爪子越过窗口边的宽度比例）、`mouth`（`idle` 画面里嘴的 `[x, y]` 位置比例，喂酸奶用）、`mouth_frames`（`idle` 开头有几帧嘴没有移开；待机会转头的外观需要设置）。

## 已知限制

- **Wayland**：会自动改走 XWayland，但尚未实测，且只能感知同样走 XWayland 的窗口。建议登录时选择 “Ubuntu on Xorg”。
- **托盘**：GNOME 需要 AppIndicator 扩展（Ubuntu 自带）。没有托盘时，隐藏和鼠标穿透不可用。
- **提醒**：只在程序运行时触发；关机期间错过的，会在下次启动后补一次。
- **其他**：同时只能养一只；没有 AI 聊天；不监听键盘。

## 开发

```
main.py             启动、单实例
pet/
  config.py         设置与开机自启
  controller.py     把下面各部分接起来
  core/             状态机、养成、台词、提醒、光标互动、喂食与毛线球规则（不依赖 Qt）
  platform/         X11 窗口查询、吸附几何、窗口联动、音效（不依赖 Qt）
  ui/               宠物窗口、气泡、粒子、桌面小道具、托盘菜单
tests/              单元测试与桌面自测
tools/              素材和预览图生成脚本
```

```bash
.venv/bin/python -E -m unittest discover -s tests   # 单元测试，不需要桌面
.venv/bin/python -E tests/e2e_x11.py                # 桌面自测，会短暂弹出测试窗口
```

`-E` 用来忽略 `PYTHONPATH`，避免 ROS 等环境的包混进来。

设置和养成进度保存在 `~/.config/desktop_pet/settings.json`。
`vendor/libxcb-cursor.so.0` 来自 xcb-util-cursor 项目，仅在系统没有安装 `libxcb-cursor0` 时使用。
