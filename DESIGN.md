---
name: Reaction 合成
description: Windows 桌面合成工具的素材选择、输出与任务反馈规范。
colors:
  primary: "#00786d"
  primary-hover: "#00675d"
  primary-pressed: "#00574f"
  sound: "#00796c"
  progress: "#008577"
  percent: "#006f64"
  success: "#006f63"
  selected: "#006b60"
  link: "#006e63"
  drop: "#e2f6f1"
  film: "#3466b0"
  focus: "#2873d4"
  warning: "#92520d"
  error: "#ac2d32"
  stop: "#a63132"
  mist: "#f3f7f8"
  sheet: "#ffffff"
  ink: "#172f40"
  path: "#283f50"
  hint: "#536978"
  button: "#273f4f"
  border: "#d4dfe4"
  divider: "#e2e9ec"
  segment: "#e1eaed"
  change: "#edf3f5"
  track: "#e4ecef"
typography:
  title: {fontFamily: "Microsoft YaHei UI", fontSize: "24px", fontWeight: 700}
  role: {fontFamily: "Microsoft YaHei UI", fontSize: "16px", fontWeight: 600}
  status: {fontFamily: "Microsoft YaHei UI", fontSize: "15px", fontWeight: 600}
  percent: {fontFamily: "Segoe UI", fontSize: "15px", fontWeight: 600}
  body: {fontFamily: "Microsoft YaHei UI", fontSize: "14px", fontWeight: 400}
  label: {fontFamily: "Microsoft YaHei UI", fontSize: "13px", fontWeight: 400}
rounded:
  track: "4px"
  mode: "6px"
  button: "7px"
  control: "9px"
  row: "10px"
  sources: "13px"
spacing:
  tight: "4px"
  detail: "6px"
  heading: "12px"
  row: "16px"
  inset: "18px"
  section: "24px"
  gutter: "30px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.sheet}"
    typography: "{typography.status}"
    rounded: "{rounded.control}"
    width: "158px"
    height: "48px"
    padding: "0 15px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-primary-pressed:
    backgroundColor: "{colors.primary-pressed}"
  button-stop:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.stop}"
    typography: "{typography.status}"
    rounded: "{rounded.control}"
    width: "158px"
    height: "48px"
  button-choose:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.button}"
    rounded: "{rounded.button}"
    width: "104px"
    height: "36px"
    padding: "0 15px"
  button-change:
    backgroundColor: "{colors.change}"
    textColor: "{colors.button}"
    rounded: "{rounded.button}"
    padding: "0 15px"
  button-link:
    textColor: "{colors.link}"
    typography: "{typography.label}"
    rounded: "{rounded.button}"
    padding: "0 4px"
  mode-switch:
    backgroundColor: "{colors.segment}"
    rounded: "{rounded.control}"
    padding: "{spacing.tight}"
  mode-selected:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.selected}"
    rounded: "{rounded.mode}"
    padding: "0 13px"
  sources:
    backgroundColor: "{colors.sheet}"
    rounded: "{rounded.sources}"
    padding: "3px"
  source-drop:
    backgroundColor: "{colors.drop}"
    rounded: "{rounded.row}"
  output:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.path}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    padding: "7px 8px 7px 14px"
  progress-track:
    backgroundColor: "{colors.track}"
    rounded: "{rounded.track}"
    height: "8px"
  progress-fill:
    backgroundColor: "{colors.progress}"
    rounded: "{rounded.track}"
---

# Design System: Reaction 合成

## Overview

**Creative North Star: "声画合成工作台"**

在浅雾灰的窗口里，用户可以并排核对每行的图标、素材名称和选择按钮。青绿波形代表录播声音，蓝色场记板代表原画。

文件名和任务状态比说明文字更醒目。合成开始后，进度和停止按钮留在原位，用户仍能核对所选素材。

**Key Characteristics:**
- 两行素材共用一块白底，图标、文字和按钮按列对齐。
- 文件名、路径和进度说明随窗口宽度伸缩。
- 任务状态、百分比和当前操作集中在底栏。

## Colors

### Primary

青绿用于应用图标和主按钮。悬停、按下时逐级加深。进度条填充略亮，百分比和成功提示用深青绿。

### Secondary

蓝色场记板标记原画，亮蓝描边标记键盘焦点。琥珀色提示需要检查的配对，红色标记失败或停止操作。

**The 状态文字 Rule.** 警告和错误都写明原因或下一步操作，颜色只辅助辨认。

### Neutral

雾灰衬底，白色用于可操作区域。深蓝用于标题和状态，路径稍浅，提示和字幕说明用灰蓝。

## Typography

Microsoft YaHei UI 用于窗口标题（24px，700）、素材与输出标题（16px，600）、状态与主按钮（15px，600）、文件名与常规按钮（14px）和说明（13px）。百分比使用 Segoe UI（15px，600），与进度条右端对齐。

**The 路径省略 Rule.** 长路径从中间省略，保留首尾，悬停可查看完整路径。

## Layout

尺寸均为 Qt 逻辑像素。窗口初始为 746 × 520，最小为 610 × 500。内容区和底栏两侧各留 30px，标题行下方留 24px。窗口增高时两行素材均分新增高度，每行至少 80px。收窄时文字区先缩，选择按钮和主按钮保持原宽。

## Elevation & Depth

界面没有投影。白底、浅灰边线和间距区分层级。两行素材之间的细线两端各缩进 18px，底栏顶边横贯窗口。

## Shapes

素材组外角最大（13px），行内悬停区域稍小（10px）。模式底板、输出栏和主按钮共用 9px 圆角。普通按钮为 7px，模式选项为 6px。图标使用圆端线条，进度条两端全圆。

## Components

- **模式切换**　白底、深青绿半粗字表示选中。单文件和批量合成分别保留已选素材。
- **素材选择**　整行可点击或拖入单个本地项目。悬停时底色变浅，拖入时用薄荷色底和青绿虚线描边。选定后用文件名或目录路径替换提示，按钮从“选择”改为“更换”。
- **字幕与输出**　字幕检测结果紧随原画。输出路径只读，“更改”调用目录选择器并自动保存，“打开目录”单独放在标题行右侧。
- **任务底栏**　状态和百分比在进度条上方，详情在下方。合成时锁定素材、模式和输出选择，主按钮换为白底红字的“停止合成”。完成后可播放成片或打开目录，失败后可重新开始。

## Do's and Don'ts

### Do

- **Do** 用图标和文字共同标识声音与画面来源。
- **Do** 保留按钮的蓝色焦点边框和长路径的完整提示。

### Don't

- **Don't** 让长文件名挤掉右侧操作按钮。
- **Don't** 仅用颜色区分任务成功、警告和失败。
