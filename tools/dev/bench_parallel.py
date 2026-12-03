"""並列解析の内訳（プロセス起動・解析）を測る（調整用）。

使い方: .venv\\Scripts\\python.exe scripts\\bench_parallel.py <画像フォルダ>
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main():
    from trenchwise.session import Session
    s = Session(memory_path=None)
    t = time.time()
    s.warm_up()
    print(f"プロセス起動＋読み込み: {time.time() - t:.1f} s")
    s.load_folder(sys.argv[1])
    t = time.time()
    s.analyze_pending()
    print(f"解析 {len(s.results)} 枚: {time.time() - t:.1f} s")
    s.set_method("otsu_legacy")
    t = time.time()
    s.analyze_pending()
    print(f"2 回目（全 {len(s.results)} 枚・方式変更）: {time.time() - t:.1f} s")
    name = s.names()[0]
    s.set_excluded(name, {99})
    t = time.time()
    s.analyze_pending()
    print(f"1 枚だけ再解析: {time.time() - t:.2f} s")
    s.shutdown()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
