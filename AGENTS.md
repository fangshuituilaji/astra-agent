## 注意事项
- 每次改动完成后，都必须创建一个对应的 Git commit，内容是中文，以便后续追踪和回滚。
- 每次改动后，都必须编写或更新相关测试，并在交付给用户前，确保所有测试和验证全部通过。本项目测试需要通过内置浏览器+浏览器操作skill来进行相应的测试。
- 每次改动完成并通过验证后，都必须同步重新打包更新桌面版软件与 Windows 安装包（执行 `.venv\Scripts\python.exe tools\build_installer.py` 更新 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe`），校验产物资源一致并实测安装/启动验证。
