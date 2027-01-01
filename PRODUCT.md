# Reaction 合成

<!-- impeccable:product-schema 1 -->

## Platform

Windows desktop

## Stack

Windows 本地程序。保留现有 Python、FFmpeg 和命令行流程，使用 PySide6 提供桌面窗口。

## Users

观看高清影视画面和主播录播混音的用户，既处理单个作品，也批量处理多集。

## Product Purpose

根据共同原声确定高清画面的播放、定格和跳转顺序。成片沿用录播音轨，字幕跟随新画面时间。

## Operating Context

默认单次选择 Reaction 视频或音频和原画视频。也可以选择两个目录，合成所有同名媒体。全局保存输出目录，能在窗口中观察合成进度。用户要求直接制作 Windows 窗口并检查实际截图。

## Capabilities and Constraints

只从原画视频的同级目录读取主文件名相同的外挂字幕，沿用原片内挂，不提供单独的字幕选择器。保留原有批量脚本、时间表和 MKV 文件。缺少共同原声时可能无法自动同步。

## Evidence on Hand

ORIGINAL、REACTIONS 和 OUTPUT 有三组实测素材及对应成片，OUTPUT/同步报告 有同步时间表及验证记录。
