/**
 * 幾何運算用的容差，單位都是公釐。
 *
 * 這些數字是格式規格的一部分（`docs/spec/shoe-file.md`）：兩種語言要用同一組，
 * 算出來的結果才對得上。Python 端讀的是由這裡產生的 `schema/shoemaker.constants.json`。
 */

/** 兩個點的距離不超過這個值，就當成同一個位置。 */
export const POINT_COINCIDENCE = 0.01;

/** 把曲線換成折線時，折線離曲線最遠不超過這個值。 */
export const FLATTEN_CHORD = 0.05;

/** 計算曲線長度時容許的誤差。 */
export const LENGTH_TOLERANCE = 0.001;

/** 切分曲線的層數上限：超過就不再往下切。正常的曲線遠遠用不到，這是防止退化的輸入切不完。 */
export const MAX_SUBDIVISION_DEPTH = 24;
