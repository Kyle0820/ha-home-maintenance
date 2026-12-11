"""把仓库根目录加入 sys.path，测试里可以直接 import custom_components.home_maintenance。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
