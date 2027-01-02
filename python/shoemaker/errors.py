"""製成核心算不下去時丟出的錯誤：固定的代號，加上問題在哪裡。

幾何的程式收到不能用的輸入（編號超出範圍、網格有破洞、點落在地圖外面）時，numpy 原本會丟
``IndexError`` 或算出一堆 ``nan``，看不出是哪一片零件、哪一個三角形。這裡統一成一種例外：

- ``code`` 是固定的英文代號（例如 ``outside-chart``），程式與測試靠它分辨是哪一種問題，文字可以之後再改。
- ``at`` 說問題在哪裡（例如 ``triangles[12]``、``charts.json charts.lateral.uv``），
  呼叫端可以在前面接上自己知道的位置（哪一個零件）。

它是 ``ValueError`` 的一種，指令列入口原本就會把 ``ValueError`` 印成一行說明並以 2 結束
（``shoemaker.cli.main``），不會丟一長串追蹤訊息給使用者。
"""

__all__ = ['CodedError']


class CodedError(ValueError):
    """有代號、有位置的錯誤。訊息的寫法固定是「位置：說明［代號］」。"""

    def __init__(self, code: str, at: str, message: str) -> None:
        super().__init__(f'{at}：{message}［{code}］')
        self.code = code
        self.at = at
        self.message = message
