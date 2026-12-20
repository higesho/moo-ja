# Redone で足された画面の文を jp::Tr() に通す（ソースの書き換え。何度流しても同じ結果）
import os, sys

SRC = r'C:\o2re\git\src\game'

# (ファイル, 元の文, 置き換え後)
EDITS = [
    ('cmbtdrw1.cpp', '"Animation speed %+d",', 'jp::Tr("Animation speed %+d"),'),
    ('cmbtdrw1.cpp', 'snprintf(out_text, out_text_size, "%d of %d", current, maximum);',
                     'snprintf(out_text, out_text_size, jp::Tr("%d of %d"), current, maximum);'),
    ('cmbtdrw1.cpp', '"%.*s%d of %d%s",', 'jp::Tr("%.*s%d of %d%s"),'),
    ('colbldg.cpp', '"You may not reload config in a multiplayer game.");', 'jp::Tr("You may not reload config in a multiplayer game."));'),
    ('colbldg.cpp', 'GENDRAW::Message_Box("config reloaded");', 'GENDRAW::Message_Box(jp::Tr("config reloaded"));'),
    ('combat1.cpp', '"You may not reload config in a multiplayer game."', 'jp::Tr("You may not reload config in a multiplayer game.")'),
    ('combat1.cpp', '"config reloaded"', 'jp::Tr("config reloaded")'),
    ('mainscr_hotkeys.cpp', '"You may not reload config in a multiplayer game."', 'jp::Tr("You may not reload config in a multiplayer game.")'),
    ('mainscr_hotkeys.cpp', '"config reloaded"', 'jp::Tr("config reloaded")'),
    ('colony_main.cpp', 'char prompt[] = "Auto Build Queue: 0-10";',
                        'char prompt[96];\n        strlcpy(prompt, jp::Tr("Auto Build Queue: 0-10"), sizeof(prompt));'),
    ('colony_main.cpp', 'char invalid[] = "Enter a queue number from 0 to 10, or leave it blank to disable autobuild.";',
                        'char invalid[200];\n        strlcpy(invalid, jp::Tr("Enter a queue number from 0 to 10, or leave it blank to disable autobuild."), sizeof(invalid));'),
    ('colony_main.cpp', 'snprintf(auto_msg, sizeof(auto_msg), "Auto Build Queue %d", autobuild_preset);',
                        'snprintf(auto_msg, sizeof(auto_msg), jp::Tr("Auto Build Queue %d"), autobuild_preset);'),
    ('colsum.cpp', 'snprintf(buffer, sizeof(buffer), "Auto Build Queue %d", autobuild_preset);',
                   'snprintf(buffer, sizeof(buffer), jp::Tr("Auto Build Queue %d"), autobuild_preset);'),
    ('combat1_boarding.cpp', '"Damper Field prevents transporter boarding."', 'jp::Tr("Damper Field prevents transporter boarding.")'),
    ('combat1_boarding.cpp', '"Ships trapped in a black hole may not be boarded."', 'jp::Tr("Ships trapped in a black hole may not be boarded.")'),
    ('combat1_boarding.cpp', '"Ships trapped in a black hole may not board."', 'jp::Tr("Ships trapped in a black hole may not board.")'),
    ('combat1_boarding.cpp', '"Phased out ships may not be boarded."', 'jp::Tr("Phased out ships may not be boarded.")'),
    ('combat_ship_health.cpp', 'GENDRAW::Warning_Box("Absorber Overloaded");', 'GENDRAW::Warning_Box(jp::Tr("Absorber Overloaded"));'),
    ('filedef.cpp', 'char error_message[] = "Error saving game.\\n";',
                    'char error_message[96];\n            strlcpy(error_message, jp::Tr("Error saving game.\\n"), sizeof(error_message));'),
    ('filedef.cpp', 'GENDRAW::Message_Box("Error saving game.");', 'GENDRAW::Message_Box(jp::Tr("Error saving game."));'),
    ('filedef.cpp', 'case 0: fmt = "SAVE%d.GAM is invalid! Try another save slot or start a NEW game"; break;',
                    'case 0: fmt = jp::Tr("SAVE%d.GAM is invalid! Try another save slot or start a NEW game"); break;'),
    ('filedef.cpp', '"(Auto Save)", sizeof(MOX::save_game_description[i].description)',
                    'jp::Tr("(Auto Save)"), sizeof(MOX::save_game_description[i].description)'),
    ('filedef.cpp', '"<< no description >>", sizeof(', 'jp::Tr("<< no description >>"), sizeof('),
    ('nextturn_runtime.cpp', '"(Auto Save)", sizeof(', 'jp::Tr("(Auto Save)"), sizeof('),
    ('loadsave.cpp', 'memcpy(MOX::save_game_description[i].description, "* INVALID *", sizeof("* INVALID *"));',
                     'strlcpy(MOX::save_game_description[i].description, jp::Tr("* INVALID *"), sizeof(MOX::save_game_description[i].description));'),
    ('loadsave.cpp', 'memcpy(local_str_buf, "* INVALID *", sizeof("* INVALID *"));',
                     'strlcpy(local_str_buf, jp::Tr("* INVALID *"), sizeof(local_str_buf));'),
    ('loadsave.cpp', ': "* INVALID *";', ': jp::Tr("* INVALID *");'),
    ('mainmenu.cpp', 'return "Credits";\n            }', 'return jp::Tr("Credits");\n            }'),
    ('mainmenu.cpp', 'return "Loaded Mods";', 'return jp::Tr("Loaded Mods");'),
    ('mainmenu.cpp', 'return "No mods loaded";', 'return jp::Tr("No mods loaded");'),
    ('mainmenu.cpp', '" more";', 'jp::Tr(" more");'),
    ('newgame.cpp', 'const_cast<char*>("Maximum");', 'const_cast<char*>(jp::Tr("Maximum"));'),
    ('newgame.cpp', 'strlcpy(localized_random_label, "Random", sizeof(localized_random_label));',
                    'strlcpy(localized_random_label, jp::Tr("Random"), sizeof(localized_random_label));'),
    ('newgame.cpp', 'strlcpy(localized_postwarp_label, "Post-warp", sizeof(localized_postwarp_label));',
                    'strlcpy(localized_postwarp_label, jp::Tr("Post-warp"), sizeof(localized_postwarp_label));'),
    ('plntsum.cpp', 'snprintf(work_buf, sizeof(work_buf), "%s Food", food_text);',
                    'snprintf(work_buf, sizeof(work_buf), jp::Tr("%s Food"), food_text);'),
    ('raceopt.cpp', '                    "%s%% Growth",\n', '                    jp::Tr("%s%% Growth"),\n'),
    ('raceopt.cpp', '                    "%s Food",\n', '                    jp::Tr("%s Food"),\n'),
    ('raceopt.cpp', '                    "%s Production",\n                    "%s Produktion",', '                    jp::Tr("%s Production"),\n                    "%s Produktion",'),
    ('raceopt.cpp', '                    "%s Research",\n', '                    jp::Tr("%s Research"),\n'),
    ('savegame.cpp', 'std::string message = "Loaded config";', 'std::string message = jp::Tr("Loaded config");'),
    ('shipmove.cpp', 'return GENDRAW::Confirmation_Box(\n                           "The fleet on course to pass the black hole will have no navigator. "\n                           "If this is not remedied the fleet will be lost at the end of the turn. Continue?") != 0;',
                     'return GENDRAW::Confirmation_Box(jp::Tr(\n                           "The fleet on course to pass the black hole will have no navigator. "\n                           "If this is not remedied the fleet will be lost at the end of the turn. Continue?")) != 0;'),
    ('shipmove.cpp', '"The fleet without navigator will be delayed by %d turn%s. Continue?",',
                     'jp::Tr("The fleet without navigator will be delayed by %d turn%s. Continue?"),'),
]


def main():
    by_file = {}
    for f, a, b in EDITS: by_file.setdefault(f, []).append((a, b))
    bad = 0
    for f, eds in by_file.items():
        p = os.path.join(SRC, f)
        raw = open(p, 'rb').read()
        crlf = b'\r\n' in raw
        s = raw.decode('utf-8').replace('\r\n', '\n')
        for a, b in eds:
            if b in s: continue
            n = s.count(a)
            if n == 0:
                print('NOT FOUND', f, a[:60]); bad += 1; continue
            s = s.replace(a, b)
        if '#include "jp.h"' not in s:
            s = s.replace('#include "pch.h"\n', '#include "pch.h"\n#include "jp.h"\n', 1)
        if crlf: s = s.replace('\n', '\r\n')
        open(p, 'wb').write(s.encode('utf-8'))
    print('files', len(by_file), 'bad', bad)


if __name__ == '__main__':
    main()
