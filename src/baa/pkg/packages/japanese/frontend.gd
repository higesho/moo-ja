extends "res://packages/antares-ui/frontend.gd"
## 日本語化: Antares UI をそのまま使い、表示する英語の文を日本語にする（ja_translation.gd）。
## Antares UI の場面と脚本は書き換えないので、ゲームの版が変わっても訳の無い文が英語のまま残るだけ。

const JaTranslation := preload("res://packages/japanese/ja_translation.gd")
var _ja: Translation


func _init() -> void:
	_ja = JaTranslation.new()
	_ja.locale = "ja"
	TranslationServer.add_translation(_ja)
	TranslationServer.set_locale("ja")


## 消える時に訳の表を外す（残したまま終わると、ゲームの終わりに落ちる）
func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and _ja != null:
		TranslationServer.remove_translation(_ja)
		_ja = null


## Antares UI の部品（views）は Antares UI の所から読む（この場面の所ではなく）。
func _views_dir() -> String:
	return "res://packages/antares-ui/views"


## 自分で文字を描く部品（右端のタブ side_tab.gd、艦隊・コロニーの矢印ボタン arrow_button.gd）は
## 自動の翻訳を通らないので、場面に入った時に label を訳す。
func _enter_tree() -> void:
	if not get_tree().node_added.is_connected(_ja_node):
		get_tree().node_added.connect(_ja_node)
	#review{   検査用の版（MO_REVIEW）だけに入れる。普通の版では pkg.py が #review{ 〜 #review} を除く
	# 検査用の版: DLL が環境変数 BAA_JP_LANG（ja / en）で今の言葉を知らせる（F12 で切り替わる）。普通の版では無いので何もしない
	if OS.get_environment("BAA_JP_LANG") != "" and not has_node("JaLangWatch"):
		var t := Timer.new()
		t.name = "JaLangWatch"
		t.wait_time = 0.2
		t.autostart = true
		t.timeout.connect(_ja_watch)
		add_child.call_deferred(t)
	#review}


#review{   検査用の版（MO_REVIEW）だけに入れる。普通の版では pkg.py が #review{ 〜 #review} を除く
var _ja_lang := ""


func _ja_watch() -> void:
	var l := OS.get_environment("BAA_JP_LANG")
	if l == "" or l == _ja_lang:
		return
	_ja_lang = l
	TranslationServer.set_locale("ja" if l == "ja" else "en")
	for n in get_tree().get_nodes_in_group("ja_label"):
		if not is_instance_valid(n):
			continue
		var en := String(n.get_meta("ja_en", ""))
		if en == "":
			continue
		var t := String(TranslationServer.translate(en)) if l == "ja" else en
		n.set("label", t if t != "" else en)
		if n.has_method("_resize"):
			n.call("_resize")
		elif n is CanvasItem:
			n.queue_redraw()

#review}

func _ja_node(n: Node) -> void:
	var s = n.get_script()
	if s == null:
		return
	var p: String = s.resource_path
	if p.ends_with("/side_tab.gd") or p.ends_with("/arrow_button.gd"):
		_ja_label.call_deferred(n)


func _ja_label(n: Node) -> void:
	if not is_instance_valid(n):
		return
	var v := String(n.get("label"))
	if v == "":
		return
	#review{   検査用の版（MO_REVIEW）だけに入れる。普通の版では pkg.py が #review{ 〜 #review} を除く
	if not n.has_meta("ja_en"):
		n.set_meta("ja_en", v)
		n.add_to_group("ja_label")
	#review}
	var t := String(TranslationServer.translate(v))
	if t != "" and t != v:
		n.set("label", t)
		if n.has_method("_resize"):
			n.call("_resize")
		elif n is CanvasItem:
			n.queue_redraw()
