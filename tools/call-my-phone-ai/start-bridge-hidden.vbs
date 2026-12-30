Option Explicit
Dim shell, nodePath, scriptPath
Set shell = CreateObject("WScript.Shell")
nodePath = """C:\Program Files\nodejs\node.exe"""
scriptPath = """D:\Developer\Mark-LIV-main\tools\call-my-phone-ai\start-bridge-supervisor.cjs"""
shell.CurrentDirectory = "D:\Developer\Mark-LIV-main\tools\call-my-phone-ai"
shell.Run nodePath & " " & scriptPath, 0, False
