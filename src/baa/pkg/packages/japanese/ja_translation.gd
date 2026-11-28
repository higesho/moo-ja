extends Translation
## 表示する英語の文 → 日本語。Godot はラベルやボタンの文を表示する時にここへ訊く（自動の翻訳）。
## ja.json: "text" = 文そのままの表、"patterns" = [正規表現, 置き換え] の並び（{1} {2}.. = 括弧の中身。
## 中身が表にあればそれも訳す）。
## 表に無い時: 大文字にした文（脚本の to_upper()）は大文字の表で引く。空白 2 つ以上・改行・「 · 」で
## つないだ文は、切れ目ごとに訳す。訳の無い文は "" を返す（英語のまま出る）。

var _map := {}
var _upper := {}
var _pats := []
var _cache := {}
var _missing := {}
var _log_path := ""
var _sep := RegEx.new()
var _alpha := RegEx.new()


func _init() -> void:
	_alpha.compile("[A-Za-z]{2}")
	_sep.compile("\\s{2,}|\\n| · |: ")
	var f := FileAccess.open("res://packages/japanese/ja.json", FileAccess.READ)
	if f == null:
		return
	var d = JSON.parse_string(f.get_as_text())
	if typeof(d) != TYPE_DICTIONARY:
		return
	_map = d.get("text", {})
	for k in _map:
		var u := String(k).to_upper()
		if not _upper.has(u):
			_upper[u] = _map[k]
	for p in d.get("patterns", []):
		var r := RegEx.new()
		if r.compile(p[0]) == OK:
			_pats.append([r, p[1]])
	var dir := OS.get_environment("BAA_JP_MISSING")
	if dir != "":
		_log_path = dir


func _inner(s: String) -> String:
	var t := _find(s, 0)
	return t if t != "" else s


func _find(s: String, depth: int) -> String:
	if _map.has(s):
		return _map[s]
	if _upper.has(s):
		return _upper[s]
	for p in _pats:
		var m: RegExMatch = p[0].search(s)
		if m == null:
			continue
		var out: String = p[1]
		for i in range(m.get_group_count(), 0, -1):
			out = out.replace("{%d}" % i, _inner(m.get_string(i)))
		return out
	if depth < 2:
		return _parts(s, depth)
	return ""


## 切れ目（空白 2 つ以上・改行・「 · 」・「: 」）で分けて、分けた所ごとに訳す。一つも訳せなければ ""
func _parts(s: String, depth: int) -> String:
	var ms := _sep.search_all(s)
	if ms.is_empty():
		return ""
	var out := ""
	var pos := 0
	var any := false
	for m in ms:
		var piece := s.substr(pos, m.get_start() - pos)
		var t := _find(piece, depth + 1) if piece.strip_edges() != "" else ""
		if t != "":
			any = true
			out += t
		else:
			out += piece
			_log(piece)
		out += m.get_string()
		pos = m.get_end()
	var last := s.substr(pos)
	var tl := _find(last, depth + 1) if last.strip_edges() != "" else ""
	if tl != "":
		any = true
		out += tl
	else:
		out += last
		_log(last)
	return out if any else ""


## 訳の無い文を書き出す（BAA_JP_MISSING があれば。訳を足す時のため）
func _log(s: String) -> void:
	if _log_path == "" or _missing.has(s) or _missing.size() >= 5000 or _alpha.search(s) == null:
		return
	_missing[s] = true
	var f := FileAccess.open(_log_path, FileAccess.READ_WRITE if FileAccess.file_exists(_log_path) else FileAccess.WRITE)
	if f:
		f.seek_end()
		f.store_line(s.c_escape())


func _get_message(src_message: StringName, _context: StringName) -> StringName:
	var s := String(src_message)
	if s.is_empty():
		return &""
	if _cache.has(s):
		return _cache[s]
	var out := _find(s, 0)
	if out == "":
		_log(s)
	if _cache.size() > 20000:
		_cache.clear()
	_cache[s] = StringName(out)
	return _cache[s]


func _get_plural_message(src_message: StringName, src_plural_message: StringName, n: int, context: StringName) -> StringName:
	return _get_message(src_message if n == 1 else src_plural_message, context)
