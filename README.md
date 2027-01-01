# reaction原画合成器

把高清原片的画面和 Reaction 录播的声音合成一个 MKV 文件。程序通过两份素材里的共同原声定位播放进度。主播暂停讲解时，原画会定格。主播回看或跳过片段时，画面和字幕也会跟着调整。

适用于 Windows，支持单文件和多集批量合成。音视频分析和导出都在本机完成。

> **先听一段录播。** 录播里需要能听到和原片相同的对白、配乐或音效。如果只有主播人声，程序就无法定位原画。多音轨原片请优先选择与录播配音相同的音轨。

<img src="docs/desktop.png" alt="单文件合成窗口，已选好录播和原画，并检测到一份同名外挂字幕" width="680">

## 安装与启动

准备 **Python 3.11 或更高版本**，将 `ffmpeg.exe` 和 `ffprobe.exe` 加入 `PATH` 或放在项目根目录。FFmpeg 需支持 `-/filter_complex` 和 `-stats_enc_pre`。已测试的组合为 Python 3.12 和 FFmpeg 9.0.2。

下载并解压仓库，或运行 `git clone https://github.com/brestain/reaction-sync.git`。在包含 `requirements.txt` 的目录打开 PowerShell，依次执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\desktop.pyw
```

以后只需运行最后一行。想双击启动，可以执行一次 `.\.venv\Scripts\python.exe .\launcher\build.py`，在项目根目录生成 `Reaction 合成.exe`。构建需要 Windows 的 .NET Framework 4.x C# 编译器。启动器会调用同目录的 Python 环境和源码，请把它留在项目目录中。

## 合成第一集

1. 选择 **单文件**，把录播视频或音频拖到 **Reaction 媒体**，把高清原片拖到 **原画视频**。两者文件名可以不同。
2. 如果有外挂字幕，把它和原画放在一起，例如 `第01集.mkv` 和 `第01集.srt`。程序也会读取原片内挂字幕，成片中可以切换或关闭字幕轨。
3. 确认输出目录，点击 **确定并开始**。默认生成 `OUTPUT\第01集 - Reaction.mkv`。整片保留录播音轨，包括主播说话声和录播里的原声。

第一次处理新片源，建议先看一段包含暂停或回看的试片。命令行中请**先写原画路径，再写录播路径**。下面的命令从录播第 5 分钟开始导出 30 秒。

```powershell
.\批量合成.cmd "D:\原画\第01集.mkv" "D:\录播\第01集.mp4" --preview 00:05:00 30
```

## 批量处理

在 **批量合成** 页面分别选择录播和原画目录。程序只扫描目录第一层，按去掉扩展名后的文件名配对。在窗口中，单文件模式会为同名成片添加编号，批量模式会跳过已有成片。

也可以在项目根目录创建 `ORIGINAL` 和 `REACTIONS` 两个文件夹，按下表放好素材后双击脚本。

| 原画放入 `ORIGINAL` | 录播放入 `REACTIONS` | 默认输出到 `OUTPUT` |
| --- | --- | --- |
| `第01集.mkv`、`第01集.srt` | `第01集.mp4` | `第01集 - Reaction.mkv` |
| `第02集.mp4` | `第02集.wav` | `第02集 - Reaction.mkv` |

- **批量合成.cmd** 逐组分析并导出。单组失败后会继续处理下一组。
- **仅分析同步.cmd** 生成可复用的时间表和便于核对的 CSV，暂不编码视频。
- **更新字幕.cmd** 用原时间表重建已有成片的字幕轨，音视频直接复制。请保留源文件和输出目录中的 `同步报告`。

如果结果显示 **需复核**，先查看输出目录下的 `合成记录.log`，再对照 `同步报告` 中的 CSV 检查跳转位置。长时间静音、持续倍速或不同版本的配音都可能影响定位。

更多用法见[使用指南](docs/guide.md)，包括[字幕格式](docs/guide.md#字幕怎样处理)、[同步原理和异常处理](docs/guide.md#同步原理和异常处理)及[命令行参数](docs/guide.md#导出选项)。

## 运行测试

安装依赖并确保 `ffmpeg` 和 `ffprobe` 在 `PATH` 中。测试会在临时目录中生成素材，无需准备原片。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
