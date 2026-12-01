# インストール済み wheel の LINE 抽出性能

`fastdxf.read_lines(path)` は、実図面 A で **19.61 倍**、実図面 B で **21.80 倍**、同じ線分を公式 `iterdxf` の速い方より高速に抽出した。比較した全方式で、通常の `ezdxf.readfile(path).modelspace().query("LINE")` と線分数・順序・全端点の float64 ビット列が一致した。測定対象はファイルを開いてから NumPy 配列が返るまで。[全試行の値・入力と配列の SHA-256](../benchmarks/results/wheel-linux-x86_64.json)

## 処理時間

単位は ms。各方式を1回ウォームアップし、実行順をローテーションして5回測った中央値を示す。「初回」は import 済みの新しいプロセスでの fastdxf の1回目で、OS のファイルキャッシュは消去していない。索引版は毎回 `iterdxf.opendxf` で開き、索引構築・抽出・クローズを含む。倍率は2方式の中央値の小さい方を fastdxf の中央値で割った値。

| 入力 | MB | LINE 数 | fastdxf 初回 | fastdxf 中央値 | iterdxf 逐次 | iterdxf 索引込み | 倍率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 実図面 A・R2010 | 7.54 | 11,556 | 50.89 | 45.31 | 1,073.97 | 888.59 | 19.61 |
| 実図面 B・R2018 | 2.17 | 2,039 | 11.44 | 8.68 | 230.75 | 189.17 | 21.80 |
| 合成 R12・小 | 0.59 | 4,096 | 6.60 | 4.75 | 181.97 | 161.09 | 33.90 |
| 合成 R12・CI 入力 | 2.41 | 16,384 | 28.72 | 24.28 | 773.51 | 725.88 | 29.89 |
| 合成 R12・大 | 9.76 | 65,536 | 100.47 | 104.64 | 3,494.28 | 2,927.16 | 27.97 |

実図面 A・B は調査に使った手元の混在図面。公開 CI では LINE、CIRCLE、ARC を1つずつ含む組を16,384回書き出した R12 を生成する。入力サイズは 2,405,534 バイトで、入力と配列のハッシュをテストで固定している。fastdxf の結果が ezdxf と違えば測定は失敗する。`iterdxf` の結果が違う図面では比較方式ごとの不一致を記録し、倍率を算出しない。[合成図面の生成と計測](../benchmarks/wheel_benchmark.py)・[モデル空間の反例を使った回帰テスト](../tests/test_wheel_benchmark.py)

## メモリ

図面・方式ごとに別の Python プロセスを起動し、import 直後の常駐メモリ（RSS）と、初回の配列取得直後のプロセス全体のピーク RSS を Linux の `/proc/self/status` から記録した。ハッシュの計算はピークの取得後に行った。RSS は MiB、出力と Rust の座標バッファの確保容量はバイトで示す。

| 入力 | 出力 | Rust 確保容量 | fastdxf import 後 → ピーク | iterdxf 逐次ピーク | iterdxf 索引ピーク | ezdxf 通常ピーク |
|---|---:|---:|---:|---:|---:|---:|
| 実図面 A | 554,688 | 786,432 | 53.68 → 61.61 | 54.75 | 68.00 | 113.29 |
| 実図面 B | 97,872 | 98,304 | 53.74 → 55.23 | 52.60 | 55.07 | 65.43 |
| 合成 R12・小 | 196,608 | 196,608 | 53.77 → 54.21 | 52.49 | 54.84 | 61.85 |
| 合成 R12・CI 入力 | 786,432 | 786,432 | 53.67 → 56.86 | 53.43 | 62.37 | 90.70 |
| 合成 R12・大 | 3,145,728 | 3,145,728 | 53.75 → 65.91 | 56.17 | 94.70 | 208.30 |

Rust は入力全体を読み、バイト列上のセクション範囲を走査して、対象 LINE の座標だけを `Vec<f64>` に蓄える。最大の合成図面では fastdxf の RSS は import 後から 12.16 MiB 増えた。逐次版の iterdxf は5図面とも fastdxf よりピーク RSS が低かった。[Rust の走査処理](../crates/fastdxf-core/src/lib.rs)

確保容量は計測区間外で同じ wheel の復号処理を呼び、変換直前の `Vec::capacity()` から取得した。5図面とも Rust の座標バッファの先頭アドレスと NumPy のデータアドレスが一致し、配列への引き渡し時に座標のコピーは発生しなかった。[NumPy への引き渡しと計測処理](../crates/fastdxf-python/src/lib.rs)

## 再現方法

実測環境は Linux x86-64、Core i9-13900H、CPython 3.12.3、rustc 1.93.0、maturin 1.11.5、fastdxf 0.1.0 の release ビルド、ezdxf 1.4.5（C 拡張有効）、NumPy 2.5.5。以下はリポジトリのルートで実行する。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install 'maturin==1.11.5'
wheel_dir=$(mktemp -d)
maturin build --release --locked --interpreter python --out "$wheel_dir"
python -m pip install 'ezdxf==1.4.5' 'numpy==2.5.5' "$wheel_dir"/fastdxf-*.whl

# 公開 CI と同じ入力で各方式を測定し、5倍以上を確認する
OPENBLAS_NUM_THREADS=1 python benchmarks/compare_lines.py --wheel --min-speedup 5

# 合成3サイズと手元の図面について個別の測定値を保存する
OPENBLAS_NUM_THREADS=1 python benchmarks/compare_lines.py --wheel --scale \
    --min-speedup 5 /path/to/A.dxf /path/to/B.dxf > results.json
```
