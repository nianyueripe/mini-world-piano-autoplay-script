# 迷你世界钢琴自动弹奏脚本

读取midi并自动演奏迷你世界钢琴。  
可以自定义配置文件自动调整音符来适配迷你世界钢琴。  
项目源自https://github.com/luern0313/WindSong-Lyre-Genshin-Impact

## 如何使用

1. 在[Release](https://github.com/nianyueripe/mini-world-piano-autoplay-script/release)页面中下载打包好的程序和midi压缩包并解压。
2. 双击运行“疯物之诗琴.exe”。
3. 在迷你世界中打开钢琴，软件内输入要弹奏乐曲前的序号，回车后切换到迷你世界游戏窗口即可。

## 关于配置文件

你可以删除配置文件（程序同目录下的configure.json）并重启程序，程序会引导你建立配置文件（或直接修改配置文件中的值）。
建议使用
乐器模式：诗琴模式 (21键，无黑键)
最低八度的音名：3
自动转调到C调：自动转换到C调
出现低于最低八度的音符：升高八度直到可以演奏
出现高于最高八度的音符：降低八度直到可以演奏
乐谱第一个八度出现钢琴黑键：降低一个半音演奏
乐谱第二个八度出现钢琴黑键：降低一个半音演奏
乐谱第三个八度出现钢琴黑键：降低一个半音演奏
MIDI文件目录：midi

## 关于乐谱midi文件

所有midi原文件均来自互联网，经修改（移调、删轨等）后用于程序演奏，需要其他乐谱可提issue。  
仓库和Release中会不定期更新新乐谱。

## 参与此项目

要贡献你的代码，请Fork后Pull Requests。  
或[提出Issue](https://github.com/nianyueripe/mini-world-piano-autoplay-script/issues)反馈问题或建议。

## 原理

读取midi文件后根据音符模拟键盘输入，故不支持连接手柄时演奏。

## 开发者

[luern0313](https://github.com/luern0313)
[deepseek大肥鱼](https://chat.deepseek.com/)

感谢：  
[CV-souryu](https://github.com/CV-souryu)  
[ulitaig](https://github.com/ulitaig)  
[yujie1315](https://github.com/yujie1315)

## 联系我

Bilibili:[https://space.bilibili.com/438915983](https://space.bilibili.com/438915983)  
Github: [https://github.com/nianyueripe/](https://github.com/nianyueripe/)  

