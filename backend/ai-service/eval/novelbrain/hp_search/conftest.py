"""평가 공통 모듈과 simulation 모듈을 import한다."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / 'simulation')]
