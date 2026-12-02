# 編集可能な図面の読込と保存のベンチマーク

PR7 は公開済みの fastdxf 0.1.0rc1 を基準に、既存の ezdxf スクリプトを高速化した際の比較方法を定める。スクリプトはモデル空間の LINE を検索し、先頭の1本の終点に (1.25, 2.5, 3.75) を加えて新しい DXF に保存する。比較する2本のスクリプトは import の1行だけが異なる。専用コマンドによる無編集起動は PR10 でこの比較に加える。[編集スクリプト](../benchmarks/edit_drawing.py)・[正式版の条件](implementation-plan.ja.md)

## rc1 の基準値

Linux x86-64、Core i9-13900H、CPython 3.12.3、ezdxf 1.4.5（C 拡張有効）、NumPy 2.5.5 で PyPI の rc1 wheel を使用した。数値はミリ秒、各5回の中央値。全5図面で rc1 は公式の読込関数を1回呼び、保存したファイルのハッシュと再読込した編集結果が公式版と一致した。

| 図面 | ezdxf 読込 | rc1 読込 | ezdxf 起動〜終了 | rc1 起動〜終了 |
|---|---:|---:|---:|---:|
| 実図面 A、R2010、7.54 MB | 1,532.75 | 1,531.90 | 3,054.63 | 3,064.86 |
| 実図面 B、R2018、2.17 MB | 302.00 | 307.05 | 755.29 | 786.90 |
| 公開混在図面、R2010、2.13 MB | 527.77 | 518.83 | 1,232.88 | 1,243.53 |
| 小図面、ASCII | 11.13 | 4.41 | 208.73 | 221.15 |
| 小図面、Binary | 10.87 | 4.27 | 212.44 | 226.08 |

公式版の別計測では、A でタグ・セクション構築が 710 ms、図形生成・登録が 709 ms、B ではそれぞれ 157 ms と 123 ms だった。PR8 のタグ復号試作は、この構造化にかかる時間と、Python に図形を返すまでの読込全体の両方で評価できる。[全試行と段階別の測定結果](../benchmarks/results/document-rc1-linux-x86_64.json)

## 再現方法

CPython 3.12 の仮想環境を有効にし、リポジトリのルートで実行する。wheel をダウンロードしてローカルファイルからインストールすると、pip が記録した配布物の SHA-256 も JSON に残る。

```bash
python -m pip download --only-binary=:all: --no-deps 'fastdxf==0.1.0rc1' -d wheels
python -m pip install wheels/fastdxf-0.1.0rc1-*.whl 'ezdxf==1.4.5' 'numpy==2.5.5'
OPENBLAS_NUM_THREADS=1 python benchmarks/compare_documents.py > baseline.json
```

任意の実図面を追加する場合は末尾にパスを渡す。各入力にはモデル空間に直接配置された LINE が1本以上必要になる。引数なしでは複数レイヤー・INSERT・ペーパー空間・XDATA を含む R2010 混在図面と、小さい同一内容の ASCII・Binary 図面を生成する。Linux の wheel CI もこの3件を使う。[計測コード](../benchmarks/compare_documents.py)

## 計測と照合

- 同じ Python 実行ファイルで毎回別プロセスを起動する。各方式1回のウォームアップ後に実行順を交替し、各5回の中央値を取る。各試行に空の出力ディレクトリを用意する。
- 読込は import 後の `readfile()` 呼出し、全体はインタープリターの起動から編集・保存して終了するまでの実時間。検索・編集と保存の内訳も記録する。
- 最初の公式 ezdxf 出力を基準とし、各試行で保存ファイル全体の SHA-256 を照合する。ハッシュシードと ezdxf のテスト用固定メタデータ設定を両方式に適用し、保存時刻・GUID 等による揺れを抑える。計測後に毎回公式 ezdxf で開き直し、編集した LINE のハンドルと終点を入力から求めた期待値と照合する。
- 別プロセスで読込を1回診断する。公式 `readfile` の呼出しを観測した場合は `upstream`、観測できなければ `unverified` と記録する。タグの型変換を含むセクション構築と図形の生成・登録を個別に測り、Linux では読込前 RSS と読込直後のプロセスのピーク RSS も記録する。
- JSON の `observed_ratio` は公式 ezdxf の中央値を fastdxf の中央値で割った観測値。rc1 では両者が同じ読込関数を実行する。正式版の判定には、今後の Rust 経路の実行確認と入出力の一致も必要になる。[個別の試行・入力と出力の SHA-256](../benchmarks/results/document-rc1-linux-x86_64.json)

## PR8 の ASCII タグ復号試作

試作は ezdxf 1.4.5 の文字コード判定を使い、Python のテキスト読取で改行とエンコーディングを揃える。Rust は GIL を解放して全セクションを走査し、数値・頂点・バイナリ値を復号する。文字列は入力バッファ内の範囲で保持する。PyO3 が公式の `DXFTag`・`DXFVertex`・`DXFBinaryTag` を生成し、`Drawing.from_tags()` が編集可能な図面を構築する。Binary DXF や未検証の ezdxf 版は試作の入口で検出する。公開 API への接続と例外の互換処理は PR9 で扱う。[非公開の読込経路](../python/fastdxf/_document.py)・[上流のタグ変換規則](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/lldxf/tagger.py#L249-L346)

PR7 と同じ Linux 環境・入力・編集スクリプトで、ローカルの release ビルドを公式 ezdxf と交替で各5回測定した。時間はミリ秒、倍率は丸める前の中央値から計算した。実図面2件は全タグのクラス・コード・値・順序が一致した。編集後の DXF は全試行で公式版と同じ SHA-256 になり、公式版で再読込した際のハンドルと終点も一致した。[全測定値・入力・wheel の SHA-256](../benchmarks/results/document-compiled-tags-linux-x86_64.json)

| 図面 | 照合タグ数 | 公式読込 | 試作読込 | 読込倍率 | 公式 起動〜終了 | 試作 起動〜終了 | 全体倍率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| A・R2010 | 425,316 | 1,452 | 1,208 | 1.202 | 2,906 | 2,672 | 1.088 |
| B・R2018 | 98,368 | 297 | 215 | 1.384 | 744 | 674 | 1.103 |
| 公開混在図面・R2010 | 154,742 | 510 | 392 | 1.301 | 1,200 | 1,091 | 1.0998 |

同じ wheel を使った別プロセスで各段階を1回計測した。表内は「経過 ms / その段階直後の RSS（MiB）」で、右端は全測定点で観測した最大のピーク RSS。A は Rust 復号後の Python タグ生成と図面構築が合計約1,138 ms を占める。正式版の読込目標1.30倍と実行全体の目標1.10倍を B は満たし、A は両方とも未達だった。A では公式版よりピーク RSS が約22 MiB 増えており、次に最適化する候補は中間タグの保持とセクション構築になる。

| 図面 | 入力・文字コード変換 | Rust 復号 | Python タグ生成 | 図面構築 | ピーク MiB（公式 / 試作） |
|---|---:|---:|---:|---:|---:|
| A | 29 / 78.2 | 27 / 94.5 | 242 / 138.0 | 895 / 139.7 | 117.9 / 139.7 |
| B | 8 / 62.4 | 6 / 66.2 | 39 / 76.0 | 148 / 75.3 | 70.0 / 76.0 |

追加のタグ照合では ezdxf 1.4.5 ソースツリー内の DXF 103件を調べた。ASCII 98件の合計727,781タグが一致し、旧形式 AC1003 の1件は公式コンパイラも必須の Y 座標欠落で拒否した。残る4件は Binary DXF。CI では対象5版の編集・保存、公開図面2件のタグ列、および生成図面での比較を実行する。[差分テスト](../tests/test_compiled_tags.py)

再現するには CPython 3.12 の仮想環境で、この PR の wheel をビルドしてインストールする。コマンド末尾に実図面のパスを渡すと同じ計測と全タグの照合を追加できる。

```bash
python -m pip install 'maturin==1.11.5' 'ezdxf==1.4.5' 'numpy==2.5.5'
wheel_dir=$(mktemp -d)
maturin build --release --locked --interpreter python --out "$wheel_dir"
python -m pip install --force-reinstall --no-deps "$wheel_dir"/fastdxf-*.whl
OPENBLAS_NUM_THREADS=1 python benchmarks/compare_documents.py --prototype > compiled-tags.json
```

## PR9 の公開 readfile

`import fastdxf as ezdxf` で読み込むと、Rust が ASCII のタグを復号してセクションとレコードの境界を求める。ENTITIES などの図形レコードは、ezdxf がその図形を構築するときに Python タグへ変換する。HEADER、ACDSDATA、未知のセクションには ezdxf のタグ列を渡す。ハンドル登録・参照解決・編集・保存には ezdxf 1.4.5 を使う。Binary、対象外の版や文字コード、Rust で確定できない構造は元の `ezdxf.readfile` で読み込む。[公開関数](../python/fastdxf/__init__.py)・[セクションの構築](../crates/fastdxf-python/src/compiled.rs)

PR7 と同じ環境で、release ビルドした開発 wheel をインストールし、公式版と交替で各5回測定した。読込時間は編集可能な Drawing が返るまで、全体時間は import から編集・保存を経てプロセスが終了するまでを含む。単位はミリ秒。実図面 A・B と公開混在図面はすべて Rust 経路を通り、全試行で保存 DXF の SHA-256 と公式版で再読込した編集結果が一致した。[各試行・入力・wheel の SHA-256](../benchmarks/results/document-public-readfile-linux-x86_64.json)

| 図面 | 公式読込 | fastdxf 読込 | 読込倍率 | 公式 起動〜終了 | fastdxf 起動〜終了 | 全体倍率 |
|---|---:|---:|---:|---:|---:|---:|
| A・R2010 | 1,502 | 1,062 | **1.414** | 2,984 | 2,513 | 1.1875 |
| B・R2018 | 298 | 203 | **1.469** | 742 | 674 | 1.0997 |
| 公開混在図面・R2010 | 532 | 372 | **1.431** | 1,240 | 1,061 | 1.1686 |

実図面2件は PR9 の読込基準1.30倍を満たした。別プロセスで読込直後に観測したピーク RSS は、公式版と fastdxf で A が 117.9 / 126.4 MiB、B が 70.1 / 71.8 MiB。起動込みでは B が正式版の1.10倍にわずかに届いておらず、PR10 で import 差し替えと無編集起動の両方を判定する。小さい Binary の診断では上流関数が1回呼ばれた。

### 図面ごとの互換照合

ezdxf 1.4.5 のソースツリーにある DXF 103件と実図面 A・B を使用した。各入力について全レイアウト・ブロックの図形順、EntityDB の型・ハンドル・所有者、レイヤーを読込直後に照合した。既存のモデル空間 LINE の終点を変更し、LINE のない図面には1本追加した。保存時に ezdxf のテスト用固定メタデータ設定を使い、出力全体のハッシュと公式版で再読込した終点を照合した。[上流サンプルのリビジョン](https://github.com/mozman/ezdxf/tree/84ae31976940f99e6d5f4d3b2e9131da02b574fe)・[照合スクリプト](../benchmarks/check_readfile_corpus.py)

| 入力 DXF 版 | Rust 保存・再読込一致 | 委譲 保存・再読込一致 | Rust 読込例外一致 | 委譲 読込例外一致 | 委譲 保存例外一致 |
|---|---:|---:|---:|---:|---:|
| AC1003 | 0 | 0 | 0 | 1 | 0 |
| AC1006 | 0 | 1 | 0 | 0 | 0 |
| AC1009（R12） | 7 | 1 | 2 | 1 | 0 |
| AC1012 | 0 | 2 | 0 | 0 | 1 |
| AC1014 | 0 | 2 | 0 | 0 | 0 |
| AC1015 | 0 | 6 | 0 | 0 | 0 |
| AC1018 | 0 | 2 | 0 | 0 | 0 |
| AC1021（R2007） | 6 | 0 | 0 | 0 | 0 |
| AC1024（R2010） | 4 | 0 | 0 | 0 | 0 |
| AC1027（R2013） | 46 | 0 | 0 | 0 | 0 |
| AC1032（R2018） | 22 | 0 | 1 | 0 | 0 |
| **合計** | **85** | **14** | **3** | **2** | **1** |

105件中100件で読込に成功し、99件は編集・保存・再読込も一致した。残る1件は上流の破損サンプル `duplicate_handles.dxf` で、楕円の軸比が範囲外のため双方とも保存時に同じ例外を返した。読込失敗5件でも例外の型・引数・ファイル名が一致した。wheel のテストでは対象5版の生成図面、日本語名・CP932、異常系、公開混在図面2件も検証する。[互換テスト](../tests/test_public_readfile.py)・[対象5版と公開図面](../tests/test_compiled_tags.py)

上記のビルド手順でこの PR の wheel をインストールしてから実行する。ベンチマークは引数なしでも公開混在図面と ASCII・Binary の小図面を測定する。

```bash
OPENBLAS_NUM_THREADS=1 python benchmarks/compare_documents.py --min-read-speedup 1.30 real-A.dxf real-B.dxf
PYTHONHASHSEED=0 python benchmarks/check_readfile_corpus.py /path/to/ezdxf-1.4.5 real-A.dxf real-B.dxf
```

## PR10 の無編集起動

`python -m fastdxf edit_drawing.py 入力.dxf 出力.dxf` は、対象プロセスの `ezdxf.readfile` と `ezdxf.filemanagement.readfile` に同じ高速読込関数を設定してからスクリプトを実行する。同じディレクトリの補助モジュールが `from ezdxf import readfile` で取得した関数もこの経路を使う。スクリプトは元の引数を受け取り、`__main__` として動く。起動時間を短くするため、配布メタデータの読込は `fastdxf.__version__` が参照された時に行う。[起動処理](../python/fastdxf/__main__.py)・[通常起動との互換テスト](../tests/test_runner.py)

Linux x86-64、CPython 3.12.3、ezdxf 1.4.5（C 拡張有効）で、公式版・import 差し替え・無編集起動の3方式を比較した。公式版と無編集起動には同一のスクリプトファイルを渡した。各方式1回のウォームアップ後、実行順を交替して各6回計測した。各方式は先頭・中央・最後で2回ずつ実行される。計測値は中央値で、起動込みには Python 起動、import、図面の読込、LINE の検索・編集、保存、プロセス終了を含む。[各試行・入出力と wheel の SHA-256](../benchmarks/results/document-script-runner-linux-x86_64.json)

| 図面 | 公式 起動〜終了 ms | import 差し替え ms | 無編集起動 ms | 起動込み倍率（import / 無編集） | 読込倍率（import / 無編集） |
|---|---:|---:|---:|---:|---:|
| A・R2010、7.54 MB | 3,583 | 2,935 | 2,996 | **1.221 / 1.196** | 1.471 / 1.468 |
| B・R2018、2.17 MB | 918 | 788 | 791 | **1.164 / 1.159** | 1.496 / 1.525 |
| 公開混在図面・R2010、2.13 MB | 1,379 | 1,248 | 1,226 | 1.105 / 1.125 | 1.341 / 1.363 |

両方式とも実図面 A・B で読込1.30倍・起動込み1.10倍の条件を満たした。5図面の全試行で保存ファイルの SHA-256 と、公式 ezdxf で再読込した LINE のハンドル・終点が一致した。小図面では通常・import・無編集の起動込み時間が ASCII で235・230・232 ms、Binary で231・230・236 ms だった。Binary の診断では両方式とも上流関数を1回呼んだ。

この PR の wheel をインストールした環境で次を実行する。引数の図面を省略すると、公開混在図面と小さい ASCII・Binary の3件を生成する。

```bash
OPENBLAS_NUM_THREADS=1 python benchmarks/compare_documents.py --runner --repeats 6 \
    --min-read-speedup 1.30 --min-process-speedup 1.10 real-A.dxf real-B.dxf
```
