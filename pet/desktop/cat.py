# The pet as a 12 by 10 grid, shared by the menu bar mark and the app icon (the window draws its own, in app.js).
CAT = (".X........X.", ".XX......XX.", ".XCX....XCX.", ".XXXXXXXXXX.", ".XEXXXXXXEX.", ".XXXXNNXXXX.",
       ".XCXWWWWXCX.", "..XWWWWWWX..", "..XXXXXXXX..", "..DD.DD.DD..")
PAINT = {"X": "#D97757", "D": "#A8502F", "C": "#F5C4B3", "W": "#F5E6D3", "E": "#2C1A12", "N": "#2C1A12"}
GROUND = "#F7F1EA"
# The icon's square, its corners and the cat's cells, as parts of the icon's side.
TILE, CORNER, CELL = 0.8, 0.18, 0.06
