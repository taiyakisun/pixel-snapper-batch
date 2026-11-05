# pixel-snapper-batch / Python 3.14

2026-11-01に専用のPython 3.14.10環境へ移行しました。旧環境・データ・旧配布物は残しています。

## 起動

ソースのプロジェクト側にある `Start-Python314.cmd` を使います。引数が必要なCLIはPowerShellやコマンドプロンプトから呼び出してください。`.py` のダブルクリックに使われるWindows全体の関連付けは変更していません。

環境: `C:\taiyakidata\Programming\AI\pixel-snapper-batch\.venv-py314`

QtのGUI・設定保存と、外部コマンドの引数・連番・バッチ指定を確認しました。Rustツールは模擬応答で検証し、本体の更新・再ビルド・実変換は実行していません。

## 固定したライブラリ

実際に導入した全パッケージを `python314-versions.json` と `requirements-py314-lock.txt` に保存しました。ロックはWindows x64・Python 3.14で解決した版と配布ファイルのハッシュを含みます。

| パッケージ | バージョン |
| --- | --- |
| PySide6 | 6.12.0 |
| PySide6_Addons | 6.12.0 |
| PySide6_Essentials | 6.12.0 |
| PySide6_Pdf | 6.12.0.140 |
| PySide6_WebEngine | 6.12.0.140 |
| shiboken6 | 6.12.0 |

## 再作成

この説明書のフォルダーでPowerShellを開き、未使用の作成先を指定します。次は既存環境を上書きしない例です。

```powershell
$Py314 = 'C:\Users\taiyakisun\AppData\Roaming\uv\python\cpython-3.14.10-windows-x86_64-none\python.exe'
$Uv314 = 'C:\Users\taiyakisun\.local\bin\uv.exe'
$New314 = Join-Path (Get-Location) '.venv-py314-recreated'
if (Test-Path -LiteralPath $New314) { throw 'Destination already exists' }
& $Uv314 --no-config venv --no-project --no-python-downloads --python $Py314 $New314
if ($LASTEXITCODE -ne 0) { throw 'Environment creation failed' }
& $Uv314 --no-config pip install --python (Join-Path $New314 'Scripts\python.exe') --require-hashes --only-binary :all: -r .\requirements-py314-lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& $Uv314 --no-config pip check --python (Join-Path $New314 'Scripts\python.exe')
```

この別名で作り直した環境を使う場合は、そのPythonを明示して起動してください。環境のフォルダーを移動・改名しないでください。付属ランチャーは上記の採用環境を参照します。

Playwrightアプリでは、新しい環境の `playwright-browsers` を `PLAYWRIGHT_BROWSERS_PATH` に設定し、そのPythonで `-m playwright install chromium` も実行します。この設定は子プロセスだけに使い、Windows全体の環境変数は変更しません。

## 戻す場合

アプリを通常終了し、保存してある旧環境か旧EXEから起動してください。変更前の起動ファイルは下の調査フォルダーの `before` に保存しています。元へ戻す場合も起動中プロセスを強制終了しないでください。

検証記録: `C:\taiyakidata\Programming\SecurityChecker\security-reports\python314-simple-20261101\pixel-snapper-batch`
