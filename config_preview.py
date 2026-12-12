# -*- coding: utf-8 -*-
"""SeewoConfig 预览版启动器：强制 --preview，只显示界面不写配置。"""
import sys

if "--preview" not in sys.argv:
    sys.argv.append("--preview")

import config_tool

if __name__ == "__main__":
    raise SystemExit(config_tool.main())
