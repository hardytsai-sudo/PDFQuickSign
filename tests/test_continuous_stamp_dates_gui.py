import tempfile
import tkinter as tk
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from PIL import Image, ImageDraw


def _event_for(app, nx, ny):
    x, y, w, h, _ = app.geom()
    return SimpleNamespace(x=round(x + nx * w), y=round(y + ny * h))


def test_continuous_check_placement_has_independent_dates_and_exports(monkeypatch):
    from quick_sign import QuickSign

    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setenv('APPDATA', td)
        source = Path(td) / 'continuous.pdf'
        with pymupdf.open() as pdf:
            pdf.new_page(width=300, height=240)
            pdf.save(source)

        root = tk.Tk()
        root.geometry('900x700')
        try:
            app = QuickSign(root, dnd_available=False, load_plugins=False)
            app.autosave_enabled.set(False)
            app.output_dir.set(td)
            assert app.add_file(str(source))
            root.update_idletasks()

            app.date_enabled.set(True)
            app.profiles[app.profile_choice.get()]['date_enabled'] = True
            app._choose_stamp_tool('check')
            assert app.signature is not None

            # Place repeatedly, including close to the bottom-right edge.
            app.on_press(_event_for(app, .18, .20))
            app.on_release()
            app.on_press(_event_for(app, .72, .82))
            app.on_release()

            item = app.files[str(source)]
            stamps = app._stamps(item, 0)
            assert len(stamps) == 2
            assert app._placement_armed is True
            assert all(app._stamp_date_text(stamp) for stamp in stamps)
            assert all('date_offset_x' in stamp and 'date_offset_y' in stamp
                       for stamp in stamps)
            assert app._date_geometry_in_page(
                stamps[1], item['doc'][0].rect, stamps[1]['sx'], stamps[1]['sy'])

            original_second = (stamps[1]['date_offset_x'], stamps[1]['date_offset_y'])
            stamps[0]['date_offset_x'] += 9
            assert (stamps[1]['date_offset_x'], stamps[1]['date_offset_y']) == original_second

            # The same validation path used by auto-save must succeed.
            assert app.build_page(item['doc'], 0, stamps).startswith(b'\x89PNG')
            assert app.save_one(str(source)) is None
            assert Path(app.last_saved[str(source)]).is_file()
        finally:
            for item in getattr(app, 'files', {}).values():
                item['doc'].close()
            root.destroy()


def test_legacy_out_of_page_date_is_repaired_before_validation(monkeypatch):
    from quick_sign import QuickSign

    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setenv('APPDATA', td)
        source = Path(td) / 'legacy.pdf'
        with pymupdf.open() as pdf:
            pdf.new_page(width=300, height=240)
            pdf.save(source)

        root = tk.Tk()
        try:
            app = QuickSign(root, dnd_available=False, load_plugins=False)
            assert app.add_file(str(source))
            app._choose_stamp_tool('cross')
            stamp = app._new_stamp_snapshot()
            stamp.update({'sx': .66, 'sy': .58,
                          'date_offset_x': 250.0, 'date_offset_y': 250.0})
            item = app.files[str(source)]
            item['positions'][0] = [stamp]

            assert app.build_page(item['doc'], 0, [stamp]).startswith(b'\x89PNG')
            geom = app._date_geometry(stamp)
            x = stamp['sx'] * item['doc'][0].rect.width + geom[0]
            y = stamp['sy'] * item['doc'][0].rect.height + geom[1]
            assert 0 <= x and x + geom[2] <= item['doc'][0].rect.width + .01
            assert 0 <= y and y + geom[3] <= item['doc'][0].rect.height + .01
        finally:
            for item in getattr(app, 'files', {}).values():
                item['doc'].close()
            root.destroy()


def test_old_check_cross_date_defaults_are_migrated_once(monkeypatch):
    from quick_sign import QuickSign

    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setenv('APPDATA', td)
        settings_dir = Path(td) / 'PDFQuickSign'
        settings_dir.mkdir()
        (settings_dir / 'settings.json').write_text(json.dumps({
            'date_enabled': True,
            'profiles': {
                '橫簽': {
                    'date_enabled': True,
                    'kind_settings': {
                        'check': {'date_enabled': False},
                        'cross': {'date_enabled': False},
                    },
                },
            },
        }), encoding='utf-8')

        root = tk.Tk()
        try:
            app = QuickSign(root, dnd_available=False, load_plugins=False)
            kinds = app.profiles['橫簽']['kind_settings']
            assert kinds['check']['date_enabled'] is True
            assert kinds['cross']['date_enabled'] is True
            assert app.settings()['settings_version'] == 2
        finally:
            root.destroy()


def test_signature_toolbar_places_real_image_repeatedly_and_exports(monkeypatch):
    from quick_sign import QuickSign

    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setenv('APPDATA', td)
        source = Path(td) / 'signature.pdf'
        with pymupdf.open() as pdf:
            pdf.new_page(width=420, height=300)
            pdf.save(source)
        signature = Path(td) / 'signature.png'
        image = Image.new('RGBA', (260, 90), (255, 255, 255, 0))
        ImageDraw.Draw(image).line((15, 55, 235, 35), fill=(15, 30, 50, 255), width=7)
        image.save(signature)

        root = tk.Tk()
        root.geometry('900x700')
        try:
            app = QuickSign(root, dnd_available=False, load_plugins=False)
            app.autosave_enabled.set(False)
            profile = app.profiles['橫簽']
            profile.update(signature_path=str(signature), stamp_kind='image',
                           date_enabled=True)
            profile['kind_settings']['image']['date_enabled'] = True
            app._choose_profile('橫簽')
            assert app.signature is not None
            assert app.add_file(str(source))
            root.update_idletasks()

            app.on_press(_event_for(app, .18, .22))
            app.on_release()
            app.on_press(_event_for(app, .58, .66))
            app.on_release()
            stamps = app._stamps(app.files[str(source)], 0)
            assert len(stamps) == 2 and app._placement_armed
            assert all(stamp['stamp_kind'] == 'image' for stamp in stamps)
            assert all(app._stamp_date_text(stamp) for stamp in stamps)
            assert app.build_page(app.files[str(source)]['doc'], 0, stamps).startswith(b'\x89PNG')
        finally:
            for item in getattr(app, 'files', {}).values():
                item['doc'].close()
            root.destroy()


def test_real_toolbar_buttons_and_canvas_binding_place_all_tools(monkeypatch):
    """Exercise the public Tk path: button.invoke -> canvas event -> placement."""
    from quick_sign import QuickSign

    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setenv('APPDATA', td)
        source = Path(td) / 'bindings.pdf'
        with pymupdf.open() as pdf:
            pdf.new_page(width=420, height=300)
            pdf.save(source)
        signature = Path(td) / 'signature.png'
        Image.new('RGBA', (180, 70), (20, 30, 50, 255)).save(signature)

        root = tk.Tk()
        root.geometry('900x700')
        try:
            app = QuickSign(root, dnd_available=False, load_plugins=False)
            app.autosave_enabled.set(False)
            profile = app.profiles['橫簽']
            profile.update(signature_path=str(signature), stamp_kind='image',
                           date_enabled=True)
            profile['kind_settings']['image']['date_enabled'] = True
            app._apply_profile('橫簽')
            assert app.add_file(str(source))
            root.update()

            buttons = (
                (app._sign_tool_button, 'image', .15),
                (app._stamp_tool_button, 'round', .38),
                (app._check_tool_button, 'check', .61),
                (app._cross_tool_button, 'cross', .80),
            )
            for button, kind, nx in buttons:
                button.invoke()
                root.update_idletasks()
                assert app.stamp_kind.get() == kind
                assert app._placement_armed and app.canvas.cget('cursor') == 'crosshair'
                assert button.instate(['selected'])
                event = _event_for(app, nx, .35)
                app.canvas.event_generate('<Button-1>', x=event.x, y=event.y)
                app.canvas.event_generate('<ButtonRelease-1>', x=event.x, y=event.y)
                root.update()

            stamps = app._stamps(app.files[str(source)], 0)
            assert [stamp['stamp_kind'] for stamp in stamps] == [
                'image', 'round', 'check', 'cross']
            app._select_tool_button.invoke()
            assert not app._placement_armed
            assert app.canvas.cget('cursor') == 'arrow'
        finally:
            for item in getattr(app, 'files', {}).values():
                item['doc'].close()
            root.destroy()


def test_round_stamp_can_be_selected_and_deleted_individually(monkeypatch):
    from quick_sign import QuickSign

    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setenv('APPDATA', td)
        source = Path(td) / 'delete-round.pdf'
        with pymupdf.open() as pdf:
            pdf.new_page(width=420, height=300)
            pdf.save(source)

        root = tk.Tk()
        root.geometry('900x700')
        try:
            app = QuickSign(root, dnd_available=False, load_plugins=False)
            app.autosave_enabled.set(False)
            assert app.add_file(str(source))
            root.update()

            app._choose_stamp_tool('round')
            event = _event_for(app, .35, .35)
            app.canvas.event_generate('<Button-1>', x=event.x, y=event.y)
            app.canvas.event_generate('<ButtonRelease-1>', x=event.x, y=event.y)
            root.update()
            item = app.files[str(source)]
            assert len(app._stamps(item, 0)) == 1
            assert app._selected_index(item, 0) == 0

            app._delete_tool_button.invoke()
            root.update()
            assert app._stamps(item, 0) == []
            assert not app._placement_armed

            app._choose_stamp_tool('round')
            app.canvas.event_generate('<Button-1>', x=event.x, y=event.y)
            app.canvas.event_generate('<ButtonRelease-1>', x=event.x, y=event.y)
            root.update()
            assert len(app._stamps(item, 0)) == 1
            app.canvas.focus_set()
            app.canvas.event_generate('<Delete>')
            root.update()
            assert app._stamps(item, 0) == []
        finally:
            for item in getattr(app, 'files', {}).values():
                item['doc'].close()
            root.destroy()
