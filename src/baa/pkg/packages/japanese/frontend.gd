extends "res://packages/antares-ui/frontend.gd"
## 日本語化: Antares UI をそのまま使い、表示する英語の文を日本語にする（ja_translation.gd）。
## Antares UI の場面と脚本は書き換えないので、ゲームの版が変わっても訳の無い文が英語のまま残るだけ。

const JaTranslation := preload("res://packages/japanese/ja_translation.gd")
static var _ja: Translation


func _init() -> void:
	if _ja == null:
		_ja = JaTranslation.new()
		_ja.locale = "ja"
		TranslationServer.add_translation(_ja)
	TranslationServer.set_locale("ja")


## Antares UI の部品（views）は Antares UI の所から読む（この場面の所ではなく）。
func _views_dir() -> String:
	return "res://packages/antares-ui/views"


## 自分で文字を描く部品（右端のタブ side_tab.gd、艦隊・コロニーの矢印ボタン arrow_button.gd）は
## 自動の翻訳を通らないので、場面に入った時に label を訳す。
func _enter_tree() -> void:
	if not get_tree().node_added.is_connected(_ja_node):
		get_tree().node_added.connect(_ja_node)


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
	var t := String(TranslationServer.translate(v))
	if t != "" and t != v:
		n.set("label", t)
		if n.has_method("_resize"):
			n.call("_resize")
		elif n is CanvasItem:
			n.queue_redraw()
