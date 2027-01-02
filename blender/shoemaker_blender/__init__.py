"""Blender 那一層：吃成品包，吐出 Blender 檔與算圖。

製成核心（``shoemaker``）不載入 Blender；這一層反過來，只有它載入。它讀的是成品包裡的檔
（``manifest.json``、``bom.json``、``3d/shoe.glb``），不重算任何尺寸：零件長什麼樣子已經在 3D 檔裡，
這裡只決定它看起來是什麼材質、從哪裡看、怎麼打光。

``pack``、``looks``、``views`` 三個模組不載入 Blender，一般的環境就能測；``scene`` 才載入。
"""
