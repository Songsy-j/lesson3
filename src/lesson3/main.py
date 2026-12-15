import json
from pathlib import Path
import flet as ft
import httpx

AREA_URL = "http://www.jma.go.jp/bosai/common/const/area.json"
FORECAST_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/{code}.json"


def find_project_root() -> Path:
    start = Path(__file__).resolve().parent
    for candidate in [start, *start.parents]:
        if (candidate / "天気コード.json").exists():
            return candidate
    return start.parent.parent


ROOT_DIR = find_project_root()
WEATHER_CODE_FILE = ROOT_DIR / "天気コード.json"
WEATHER_ICON_DIR = ROOT_DIR / "weather 2"


def load_weather_codes() -> dict:
    if not WEATHER_CODE_FILE.exists():
        return {}
    raw = json.loads(WEATHER_CODE_FILE.read_text(encoding="utf-8"))
    return {str(k).strip(): v for k, v in raw.items()}


WEATHER_CODES = load_weather_codes()


def fetch_json(url: str):
    with httpx.Client(timeout=10.0, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.json()


def parse_forecast(data: list) -> list[dict]:
    cards = []
    if not data:
        return cards

    series_list = data[0].get("timeSeries", [])
    dates = []
    codes = []
    temps_by_date: dict[str, list[str]] = {}

    for ts in series_list:
        time_defs = ts.get("timeDefines", [])
        areas = ts.get("areas", [])
        if not areas:
            continue
        area0 = areas[0]
        if "weatherCodes" in area0 and not dates:
            dates = time_defs
            codes = area0.get("weatherCodes", [])
        if "temps" in area0:
            for dt_str, t in zip(time_defs, area0.get("temps", [])):
                temps_by_date.setdefault(dt_str[:10], []).append(t if t != "" else "—")

    if len(data) > 1:
        for ts in data[1].get("timeSeries", []):
            time_defs = ts.get("timeDefines", [])
            areas = ts.get("areas", [])
            if not areas:
                continue
            area0 = areas[0]
            if "weatherCodes" in area0:
                existing = {d[:10] for d in dates}
                for dt_str, c in zip(time_defs, area0.get("weatherCodes", [])):
                    if dt_str[:10] not in existing:
                        dates.append(dt_str)
                        codes.append(c)
            if "tempsMin" in area0 or "tempsMax" in area0:
                t_mins = area0.get("tempsMin", [])
                t_maxs = area0.get("tempsMax", [])
                for idx, dt_str in enumerate(time_defs):
                    mn = t_mins[idx] if idx < len(t_mins) and t_mins[idx] != "" else "—"
                    mx = t_maxs[idx] if idx < len(t_maxs) and t_maxs[idx] != "" else "—"
                    temps_by_date[dt_str[:10]] = [mn, mx]

    for i, dt_str in enumerate(dates):
        day_key = dt_str[:10]
        w_code = str(codes[i]).strip() if i < len(codes) else ""
        info = WEATHER_CODES.get(w_code)
        svg_name = str(info[0]).strip() if info and len(info) > 0 else "100.svg"
        w_text = str(info[3]).strip() if info and len(info) > 3 else w_code

        svg_disk_file = WEATHER_ICON_DIR / svg_name
        svg_src = f"weather 2/{svg_name}" if svg_disk_file.exists() else ""

        t_list = temps_by_date.get(day_key, [])
        if len(t_list) >= 2:
            t_min, t_max = t_list[0], t_list[1]
        elif len(t_list) == 1:
            t_min, t_max = "—", t_list[0]
        else:
            t_min, t_max = "—", "—"

        cards.append(
            {
                "date": day_key,
                "svg_path": svg_src,
                "weather": w_text,
                "min": t_min,
                "max": t_max,
            }
        )
    return cards


def build_weather_visual(svg_path: str, weather_text: str):
    if svg_path:
        return ft.Image(src=svg_path, width=52, height=52, fit=ft.BoxFit.CONTAIN)
    if "雪" in weather_text:
        return ft.Icon(ft.Icons.AC_UNIT, size=40, color=ft.Colors.LIGHT_BLUE)
    if "雨" in weather_text:
        return ft.Icon(ft.Icons.UMBRELLA, size=40, color=ft.Colors.BLUE)
    if "曇" in weather_text and "晴" not in weather_text:
        return ft.Icon(ft.Icons.CLOUD, size=40, color=ft.Colors.GREY)
    return ft.Icon(ft.Icons.WB_SUNNY, size=40, color=ft.Colors.ORANGE)


class ForecastCard(ft.Card):
    def __init__(
        self,
        date_str: str = "",
        svg_path: str = "",
        weather_text: str = "",
        temp_min: str = "—",
        temp_max: str = "—",
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.content = ft.Container(
            padding=14,
            bgcolor=ft.Colors.WHITE,
            border_radius=12,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                controls=[
                    ft.Text(date_str, weight=ft.FontWeight.BOLD, color=ft.Colors.BLACK),
                    build_weather_visual(svg_path, weather_text),
                    ft.Text(weather_text, text_align=ft.TextAlign.CENTER, max_lines=2, color=ft.Colors.BLACK),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=4,
                        controls=[
                            ft.Text(f"{temp_min}°C", color=ft.Colors.BLUE),
                            ft.Text("/", color=ft.Colors.GREY_700),
                            ft.Text(f"{temp_max}°C", color=ft.Colors.RED),
                        ],
                    ),
                ],
            ),
        )


def make_office_handler(callback, code: str, name: str):
    def _handler(_e):
        if callback:
            callback(code, name)
    return _handler


class RegionSidebar(ft.Container):
    def __init__(self, on_select=None, **kwargs):
        kwargs.setdefault("width", 260)
        kwargs.setdefault("bgcolor", ft.Colors.BLUE_GREY_800)
        super().__init__(**kwargs)
        self.on_select = on_select

        area_data = fetch_json(AREA_URL)
        centers = area_data.get("centers", {})
        offices = area_data.get("offices", {})

        tiles = []
        for center_code, center_info in centers.items():
            children = []
            for office_code in center_info.get("children", []):
                office_info = offices.get(office_code)
                if office_info:
                    children.append(
                        ft.ListTile(
                            title=ft.Text(office_info["name"], color=ft.Colors.WHITE),
                            subtitle=ft.Text(office_code, color=ft.Colors.BLUE_GREY_200),
                            on_click=make_office_handler(self.on_select, office_code, office_info["name"]),
                        )
                    )
            tiles.append(
                ft.ExpansionTile(
                    title=ft.Text(center_info["name"], color=ft.Colors.WHITE),
                    subtitle=ft.Text(center_code, color=ft.Colors.BLUE_GREY_200),
                    controls=children,
                )
            )

        self.content = ft.ListView(controls=tiles, expand=True)


def main(page: ft.Page):
    page.title = "天気予報アプリ"
    page.appbar = ft.AppBar(
        title=ft.Text("天気予報"),
        bgcolor=ft.Colors.INDIGO_900,
        color=ft.Colors.WHITE,
    )

    status = ft.Text("左側から地域を選択してください", size=14, color=ft.Colors.BLACK)
    grid = ft.ResponsiveRow(spacing=12, run_spacing=12)

    def handle_select(code: str, name: str):
        status.value = f"{name}（{code}）の予報を取得中..."
        grid.controls.clear()
        page.update()

        try:
            raw = fetch_json(FORECAST_URL.format(code=code))
            for item in parse_forecast(raw):
                grid.controls.append(
                    ft.Container(
                        col={"xs": 12, "sm": 6, "md": 4, "lg": 3},
                        content=ForecastCard(
                            date_str=item["date"],
                            svg_path=item["svg_path"],
                            weather_text=item["weather"],
                            temp_min=item["min"],
                            temp_max=item["max"],
                        ),
                    )
                )
            status.value = f"{name}（{code}）の天気予報"
        except Exception as e:
            status.value = f"取得エラー: {e}"

        page.update()

    sidebar = RegionSidebar(on_select=handle_select)
    main_panel = ft.Container(
        expand=True,
        padding=20,
        bgcolor=ft.Colors.BLUE_GREY_100,
        content=ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=14,
            controls=[status, grid],
        ),
    )

    page.add(ft.Row(expand=True, spacing=0, controls=[sidebar, main_panel]))


if __name__ == "__main__":
    ft.run(main, assets_dir=str(ROOT_DIR))
