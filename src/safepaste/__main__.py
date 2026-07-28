"""`python -m safepaste` 與 PyInstaller 打包的進入點。

打包檔需要一個真正的 .py 當進入點（console_scripts 那個 entry point 凍結後不存在），
兩邊共用同一個 main() 才不會出現「指令列能跑、安裝檔不能跑」這種只在發佈後才發現的落差。
"""

from safepaste.cli import main

if __name__ == "__main__":
    main()
