"""Dash dashboard: earthquakes of magnitude 4.0 or higher in the Eastern
Mediterranean and the Lebanese populated places nearest to them.

Run the pipeline first, then:  python dashboard/app.py
and open http://127.0.0.1:8050 in a browser.
"""
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
from dash import Dash, Input, Output, callback, dcc, html

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "warehouse" / "earthquakes.db"

# The dashboard reads only the star schema: the fact table joined to its dimensions
QUERY = """
SELECT f.event_id, f.event_time_utc, d.year, d.month, f.magnitude, f.magnitude_class,
       f.depth_km, f.latitude, f.longitude, f.distance_km, f.distance_band, f.place_text,
       r.region_name, p.place_name, p.governorate
FROM fact_earthquake AS f
JOIN dim_date   AS d ON d.date_key = f.date_key
JOIN dim_region AS r ON r.region_key = f.region_key
JOIN dim_place  AS p ON p.place_key = f.place_key
WHERE d.year BETWEEN ? AND ?
  AND f.magnitude >= ?
  AND f.distance_km <= ?
"""

# Colours: fixed per region so a filter never repaints a region
REGION_GROUPS = ["Turkey", "Greece", "Cyprus", "Other"]
REGION_COLORS = {"Turkey": "#257de0", "Greece": "#f47230", "Cyprus": "#00b894",
                 "Other": "#9c9c9c"}
CLASS_ORDER = ["Light (4.0 to 4.9)", "Moderate (5.0 to 5.9)", "Strong (6.0 to 6.9)",
               "Major (7.0 to 7.9)"]
CLASS_COLORS = dict(zip(CLASS_ORDER, ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]))
BAR_COLOR = "#257de0"
TEXT = "#1f2a36"
MUTED = "#56636f"
GRID = "#e3e7eb"
FONT = "-apple-system, Segoe UI, Helvetica, Arial, sans-serif"

DISTANCE_OPTIONS = [
    {"label": "Any distance", "value": 100000},
    {"label": "Within 500 km", "value": 500},
    {"label": "Within 200 km", "value": 200},
    {"label": "Within 100 km", "value": 100},
    {"label": "Within 50 km", "value": 50},
]


def read_table(sql, params=()):
    """Run a query on the warehouse and return a DataFrame."""
    conn = sqlite3.connect(DB_PATH)
    try:
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()


def year_range():
    """First and last year that have earthquakes in the warehouse."""
    row = read_table("SELECT MIN(d.year) AS first, MAX(d.year) AS last FROM fact_earthquake f "
                     "JOIN dim_date d ON d.date_key = f.date_key")
    return int(row["first"].iloc[0]), int(row["last"].iloc[0])


def other_regions():
    """Region names of dim_region that the dashboard groups under Other."""
    names = read_table("SELECT region_name FROM dim_region ORDER BY region_name")["region_name"]
    return [name for name in names if name not in REGION_GROUPS]


def load_events(first_year, last_year, min_magnitude, max_distance, regions):
    events = read_table(QUERY, (first_year, last_year, min_magnitude, max_distance))
    events["region_group"] = events["region_name"].where(
        events["region_name"].isin(REGION_GROUPS), "Other")
    return events[events["region_group"].isin(regions)]


def style(fig, height):
    """Quiet chart style: white surface, thin grey grid, dark text."""
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family=FONT, size=13, color=TEXT),
        legend=dict(orientation="h", y=1.08, x=0, title_text=""),
        hoverlabel=dict(bgcolor="white", font_color=TEXT, font_family=FONT),
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickfont_color=MUTED)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickfont_color=MUTED)
    return fig


def yearly_chart(events, first_year, last_year):
    """Chart 1: number of earthquakes per year, split by region."""
    years = list(range(first_year, last_year + 1))
    counts = (events.groupby(["year", "region_group"]).size()
              .unstack(fill_value=0).reindex(index=years, columns=REGION_GROUPS, fill_value=0))
    long = counts.reset_index().melt(id_vars="year", var_name="Region", value_name="Earthquakes")
    long = long[long["Earthquakes"] > 0]  # an empty segment would still draw a thin line
    fig = px.bar(long, x="year", y="Earthquakes", color="Region",
                 category_orders={"Region": REGION_GROUPS},
                 color_discrete_map=REGION_COLORS)
    fig.update_traces(marker_line_color="white", marker_line_width=2,
                      hovertemplate="%{x}: %{y} earthquakes<extra>%{fullData.name}</extra>")
    totals = counts.sum(axis=1)
    fig.add_scatter(x=years, y=totals, mode="text", text=[f"{t:,}" for t in totals],
                    textposition="top center", textfont=dict(color=TEXT, size=13),
                    showlegend=False, hoverinfo="skip")
    fig.update_xaxes(title_text="", tickmode="array", tickvals=years)
    fig.update_yaxes(title_text="Earthquakes", range=[0, max(totals.max(), 1) * 1.15])
    fig.update_layout(bargap=0.45)
    return style(fig, 360)


def places_chart(events):
    """Chart 2: Lebanese populated places that are most often the nearest one."""
    top = (events.groupby(["place_name", "governorate"], dropna=False)
           .agg(earthquakes=("event_id", "count"), mean_km=("distance_km", "mean"),
                closest_km=("distance_km", "min"))
           .reset_index().sort_values(["earthquakes", "closest_km"], ascending=[False, True])
           .head(10).iloc[::-1])
    top["governorate"] = top["governorate"].fillna("unknown")
    fig = px.bar(top, x="earthquakes", y="place_name", orientation="h",
                 custom_data=["governorate", "mean_km", "closest_km"], text="earthquakes")
    fig.update_traces(marker_color=BAR_COLOR, textposition="outside", cliponaxis=False,
                      textfont_color=TEXT,
                      hovertemplate=("<b>%{y}</b> (%{customdata[0]})<br>"
                                     "%{x} earthquakes<br>mean distance %{customdata[1]:.0f} km"
                                     "<br>closest %{customdata[2]:.0f} km<extra></extra>"))
    fig.update_xaxes(title_text="Earthquakes for which this place is the nearest",
                     showgrid=True, gridcolor=GRID)
    fig.update_yaxes(title_text="", gridcolor="white")
    fig.update_layout(bargap=0.35)
    return style(fig, 360)


def monthly_chart(events, first_year, last_year):
    """Chart 3: number of earthquakes per month, split by region.

    Every month of the selected years is on the axis, also the months without
    earthquakes, so the sequences stand out from the quiet months.
    """
    months = pd.date_range(f"{first_year}-01-01", f"{last_year}-12-01", freq="MS")
    month_start = pd.to_datetime(dict(year=events["year"], month=events["month"], day=1))
    counts = (events.assign(month_start=month_start)
              .groupby(["month_start", "region_group"]).size()
              .unstack(fill_value=0).reindex(index=months, columns=REGION_GROUPS, fill_value=0))
    counts.index.name = "month_start"
    long = counts.reset_index().melt(id_vars="month_start", var_name="Region",
                                     value_name="Earthquakes")
    long = long[long["Earthquakes"] > 0]
    fig = px.bar(long, x="month_start", y="Earthquakes", color="Region",
                 category_orders={"Region": REGION_GROUPS},
                 color_discrete_map=REGION_COLORS)
    fig.update_traces(marker_line_width=0,
                      hovertemplate="%{x|%B %Y}: %{y} earthquakes<extra>%{fullData.name}</extra>")
    totals = counts.sum(axis=1)
    if totals.max() > 0 and (totals == totals.max()).sum() == 1:
        # label the busiest month, only when one month is clearly the busiest
        busiest = totals.idxmax()
        fig.add_annotation(x=busiest, y=totals.max(), yshift=4, showarrow=False,
                           yanchor="bottom", font=dict(color=TEXT, size=13),
                           text=f"{busiest:%B %Y}: {totals.max():,}")
    fig.update_xaxes(title_text="", dtick="M12", tickformat="%Y", ticklabelmode="period")
    fig.update_yaxes(title_text="Earthquakes", range=[0, max(totals.max(), 1) * 1.18])
    fig.update_layout(bargap=0.15)
    return style(fig, 300)


def band_order():
    """The distance bands of the warehouse, from the nearest to the farthest."""
    return read_table("SELECT distance_band FROM fact_earthquake GROUP BY distance_band "
                      "ORDER BY MIN(distance_km)")["distance_band"].tolist()


def distance_chart(events):
    """Chart 4: earthquakes in each distance band (business rule 3).

    Every band stays on the chart, with 0 when the filters leave it empty.
    """
    order = band_order()
    counts = events["distance_band"].value_counts().reindex(order, fill_value=0)
    bands = pd.DataFrame({"distance_band": order, "earthquakes": counts.values}).iloc[::-1]
    fig = px.bar(bands, x="earthquakes", y="distance_band", orientation="h")
    fig.update_traces(marker_color=BAR_COLOR, texttemplate="%{x:,}", textposition="outside",
                      cliponaxis=False, textfont_color=TEXT,
                      hovertemplate="%{y}: %{x:,} earthquakes<extra></extra>")
    fig.update_xaxes(title_text="Earthquakes", showgrid=True, gridcolor=GRID,
                     range=[0, max(bands["earthquakes"].max(), 1) * 1.15])
    fig.update_yaxes(title_text="", gridcolor="white")
    fig.update_layout(bargap=0.45)
    return style(fig, 480)


def map_chart(events):
    """Chart 5: map of the epicentres, darker blue for stronger earthquakes.

    scatter_geo draws the map as SVG, so it needs no WebGL and no map tiles.
    The browser downloads the country outlines from cdn.plot.ly when the page
    opens, so this map needs an internet connection. The other charts do not.
    """
    events = events.sort_values("magnitude")  # strong earthquakes drawn on top
    fig = px.scatter_geo(
        events, lat="latitude", lon="longitude", color="magnitude_class",
        category_orders={"magnitude_class": CLASS_ORDER}, color_discrete_map=CLASS_COLORS,
        hover_name="place_text",
        hover_data={"magnitude": ":.1f", "event_time_utc": True, "place_name": True,
                    "distance_km": ":.0f", "latitude": False, "longitude": False,
                    "magnitude_class": False},
        labels={"event_time_utc": "time (UTC)", "place_name": "nearest Lebanese place",
                "distance_km": "distance (km)"},
    )
    fig.update_traces(marker=dict(size=8, line=dict(width=1, color="white")))
    fig.update_geos(
        projection_type="mercator", lataxis_range=[29.5, 42.5], lonaxis_range=[24.5, 42.5],
        showland=True, landcolor="#f2f2ef", showocean=True, oceancolor="#e4eef7",
        showcountries=True, countrycolor="#b5b5b5", coastlinecolor="#b5b5b5",
        showframe=False, resolution=50,
    )
    style(fig, 480)
    # legend above the map, so it never covers an epicentre
    fig.update_layout(margin=dict(l=10, r=10, t=56, b=10),
                      legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, title_text=""))
    return fig


def closest_table(events):
    """Table: the ten earthquakes closest to a Lebanese populated place."""
    rows = events.sort_values(["distance_km", "event_time_utc"]).head(10)
    header = [html.Th("Date (UTC)"), html.Th("Magnitude", className="num"),
              html.Th("USGS location"), html.Th("Nearest Lebanese place"),
              html.Th("Governorate"), html.Th("Distance (km)", className="num")]
    body = [html.Tr([html.Td(r.event_time_utc[:10]),
                     html.Td(f"{r.magnitude:.1f}", className="num"),
                     html.Td(r.place_text), html.Td(r.place_name),
                     html.Td(r.governorate if isinstance(r.governorate, str) else ""),
                     html.Td(f"{r.distance_km:.0f}", className="num")])
            for r in rows.itertuples()]
    if not body:
        body = [html.Tr(html.Td("No earthquake matches these filters.", colSpan=6))]
    return html.Table([html.Thead(html.Tr(header)), html.Tbody(body)], className="table")


def plural(count, word):
    """1 earthquake, 2 earthquakes."""
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def stat(label, value_id):
    return html.Div([html.Div(label, className="stat-label"), html.Div(id=value_id)],
                    className="stat")


def stat_value(value, detail):
    """The big number of a stat card and the short line under it."""
    return [html.Div(value, className="stat-value"), html.Div(detail, className="stat-detail")]


def card(title, note, content):
    """A white card with a title, one line that explains the chart, and the chart."""
    return html.Div([html.H3(title), html.P(note, className="note"), content],
                    className="card")


def make_layout():
    if not DB_PATH.exists():
        return html.Div([html.H1("No data yet"),
                         html.P("Run python run_pipeline.py first, then start the dashboard again.")],
                        className="page")
    first, last = year_range()
    header = html.Header(html.Div([
        html.Div(f"DSC 620 project, {first} to {last}", className="kicker"),
        html.H1("Earthquakes of magnitude 4.0 or higher in the Eastern Mediterranean"),
        html.P("How did the number of earthquakes change each year, and which populated "
               "places in Lebanon are nearest to them?", className="subtitle"),
    ], className="header-inner"), className="header")
    page = html.Div([
        html.Div([
            html.Div([
                html.Div([html.Label("Years"),
                          dcc.RangeSlider(id="years", min=first, max=last, step=1,
                                          value=[first, last],
                                          marks={y: str(y) for y in range(first, last + 1)})],
                         className="filter wide"),
                html.Div([html.Label("Minimum magnitude"),
                          dcc.Slider(id="min-magnitude", min=4.0, max=7.0, step=0.5, value=4.0,
                                     marks={m: f"{m:.1f}" for m in [4.0, 5.0, 6.0, 7.0]})],
                         className="filter"),
                html.Div([html.Label("Distance to the nearest Lebanese place"),
                          dcc.Dropdown(id="max-distance", options=DISTANCE_OPTIONS, value=100000,
                                       clearable=False)],
                         className="filter"),
                html.Div([html.Label("Region of the epicentre"),
                          dcc.Checklist(id="regions", options=REGION_GROUPS, value=REGION_GROUPS,
                                        inline=True, className="regions")],
                         className="filter regions-filter"),
            ], className="filters"),
            html.P("Other covers " + ", ".join(other_regions()) + ".", className="filters-note"),
        ], className="filter-bar"),

        html.Div([stat("Earthquakes", "stat-count"), stat("Busiest year", "stat-year"),
                  stat("Strongest", "stat-strongest"),
                  stat("Closest to a Lebanese place", "stat-closest")], className="stats"),

        html.Div([
            card("Earthquakes per year",
                 "Each bar is one year in UTC, split by the region of the epicentre.",
                 dcc.Graph(id="yearly-chart", config={"displaylogo": False})),
            card("Lebanese places nearest to these earthquakes",
                 "The ten places that are most often the nearest populated place.",
                 dcc.Graph(id="places-chart", config={"displaylogo": False})),
        ], className="row"),
        card("Earthquakes per month",
             "Every month of the selected years, so the earthquake sequences stand out. "
             "A label marks the busiest month when there is only one.",
             dcc.Graph(id="monthly-chart", config={"displaylogo": False})),
        html.Div([
            card("Where the earthquakes were",
                 "Each dot is one epicentre. Darker blue means a stronger earthquake.",
                 dcc.Graph(id="map-chart", config={"displaylogo": False})),
            card("How far from Lebanon",
                 "Distance from each epicentre to its nearest Lebanese populated place.",
                 dcc.Graph(id="distance-chart", config={"displaylogo": False})),
        ], className="row"),
        card("The ten earthquakes closest to a Lebanese populated place",
             "Sorted by distance. The question marks in some USGS locations are in the "
             "source data.",
             html.Div(id="closest-table")),

        html.Footer("Data: U.S. Geological Survey earthquake catalogue (public domain) and "
                    "GeoNames (CC BY 4.0). The dashboard reads the star schema built by "
                    "python run_pipeline.py.", className="footer"),
    ], className="page")
    return html.Div([header, page])


app = Dash(__name__, title="Eastern Mediterranean earthquakes")
app.layout = make_layout

FILTERS = [Input("years", "value"), Input("min-magnitude", "value"),
           Input("max-distance", "value"), Input("regions", "value")]


@callback(
    Output("stat-count", "children"), Output("stat-year", "children"),
    Output("stat-strongest", "children"), Output("stat-closest", "children"),
    *FILTERS,
)
def update_numbers(years, min_magnitude, max_distance, regions):
    """Callback 1: the four numbers at the top."""
    events = load_events(years[0], years[1], min_magnitude, max_distance, regions)
    if events.empty:
        none = stat_value("none", "no earthquake")
        return stat_value("0", "no earthquake matches these filters"), none, none, none
    per_year = events.groupby("year").size()
    strongest = events.loc[events["magnitude"].idxmax()]
    closest = events.loc[events["distance_km"].idxmin()]
    period = str(years[0]) if years[0] == years[1] else f"{years[0]} to {years[1]}"
    return (stat_value(f"{len(events):,}", f"{period}, magnitude {min_magnitude:.1f} or higher"),
            stat_value(str(per_year.idxmax()), plural(per_year.max(), "earthquake")),
            stat_value(f"M {strongest['magnitude']:.1f}",
                       f"{strongest['event_time_utc'][:10]}, {strongest['region_name']}"),
            stat_value(f"{closest['distance_km']:.0f} km",
                       f"from {closest['place_name']}, {closest['event_time_utc'][:10]}"))


@callback(
    Output("yearly-chart", "figure"), Output("places-chart", "figure"),
    Output("monthly-chart", "figure"), Output("map-chart", "figure"),
    Output("distance-chart", "figure"), Output("closest-table", "children"),
    *FILTERS,
)
def update_charts(years, min_magnitude, max_distance, regions):
    """Callback 2: the five charts and the table."""
    events = load_events(years[0], years[1], min_magnitude, max_distance, regions)
    return (yearly_chart(events, years[0], years[1]), places_chart(events),
            monthly_chart(events, years[0], years[1]), map_chart(events),
            distance_chart(events), closest_table(events))


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=8050)
