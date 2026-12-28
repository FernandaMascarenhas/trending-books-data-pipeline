from datetime import date

import pandas as pd
import plotly.express as px
import psycopg
import streamlit as st

from trending_books_data_pipeline.common.config import get_settings

st.set_page_config(
    page_title="Trending Books — Inteligência Editorial",
    page_icon="📚",
    layout="wide",
)


@st.cache_data(ttl=300)
def run_query(query: str, params: tuple[object, ...] = ()) -> pd.DataFrame:
    settings = get_settings()
    with psycopg.connect(settings.postgres.url) as conn, conn.cursor() as cur:
        cur.execute(query, params)
        columns = [col.name for col in cur.description or ()]
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=columns)


@st.cache_data(ttl=300)
def load_available_dates() -> list[date]:
    df = run_query("SELECT date_day FROM gold.dim_date ORDER BY date_day DESC;")
    return df["date_day"].tolist()


@st.cache_data(ttl=300)
def load_ranking(extraction_date: date, period: str) -> pd.DataFrame:
    query = """
        WITH authors_agg AS (
            SELECT
                bridge.work_id,
                string_agg(authors.author_name, ', ' ORDER BY authors.author_name) AS authors
            FROM gold.bridge_book_authors AS bridge
            JOIN gold.dim_authors AS authors
                ON bridge.author_id = authors.author_id
            GROUP BY bridge.work_id
        )
        SELECT
            fct.rank_position,
            books.cover_url,
            books.title,
            authors_agg.authors,
            books.publication_decade,
            books.page_count,
            books.length_category,
            fct.rating_avg,
            fct.rating_count,
            fct.saleability,
            fct.retail_price_brl,
            fct.price_tier,
            fct.trend_profile
        FROM gold.fct_trending_snapshots AS fct
        JOIN gold.dim_books AS books
            ON fct.work_id = books.work_id
        LEFT JOIN authors_agg
            ON fct.work_id = authors_agg.work_id
        WHERE fct.extraction_date = %s
          AND fct.period = %s
        ORDER BY fct.rank_position;
    """
    return run_query(query, (extraction_date, period))


@st.cache_data(ttl=300)
def load_genres(extraction_date: date, period: str) -> pd.DataFrame:
    query = """
        SELECT
            genres.genre_name,
            COUNT(DISTINCT fct.work_id) AS obras,
            ROUND(AVG(fct.rank_position)::numeric, 1) AS posicao_media
        FROM gold.fct_trending_snapshots AS fct
        JOIN gold.bridge_book_genres AS bridge
            ON fct.work_id = bridge.work_id
        JOIN gold.dim_genres AS genres
            ON bridge.genre_id = genres.genre_id
        WHERE fct.extraction_date = %s
          AND fct.period = %s
        GROUP BY genres.genre_name
        ORDER BY obras DESC, posicao_media ASC;
    """
    return run_query(query, (extraction_date, period))


@st.cache_data(ttl=300)
def load_decade_genre_matrix(extraction_date: date, period: str) -> pd.DataFrame:
    query = """
        SELECT
            books.publication_decade,
            genres.genre_name,
            COUNT(DISTINCT fct.work_id) AS obras
        FROM gold.fct_trending_snapshots AS fct
        JOIN gold.dim_books AS books
            ON fct.work_id = books.work_id
        JOIN gold.bridge_book_genres AS bridge
            ON fct.work_id = bridge.work_id
        JOIN gold.dim_genres AS genres
            ON bridge.genre_id = genres.genre_id
        WHERE fct.extraction_date = %s
          AND fct.period = %s
          AND books.publication_decade IS NOT NULL
        GROUP BY books.publication_decade, genres.genre_name;
    """
    return run_query(query, (extraction_date, period))


@st.cache_data(ttl=300)
def load_pipeline_health() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df_match = run_query(
        """
        SELECT match_strategy, match_confidence, COUNT(*) AS obras
        FROM gold.dim_books
        GROUP BY match_strategy, match_confidence
        ORDER BY obras DESC;
        """
    )
    df_coverage = run_query(
        """
        SELECT
            COUNT(*) AS total_books,
            ROUND(AVG(CASE WHEN page_count IS NOT NULL THEN 100.0 ELSE 0.0 END)::numeric, 1) AS pct_pages,
            ROUND(AVG(CASE WHEN isbn_13 IS NOT NULL THEN 100.0 ELSE 0.0 END)::numeric, 1) AS pct_isbn13,
            ROUND(AVG(CASE WHEN match_strategy != 'unmatched' THEN 100.0 ELSE 0.0 END)::numeric, 1) AS pct_matched
        FROM gold.dim_books;
        """
    )
    df_history = run_query(
        """
        SELECT
            extraction_date,
            COUNT(*) AS snapshots,
            COUNT(DISTINCT work_id) AS obras_unicas
        FROM gold.fct_trending_snapshots
        GROUP BY extraction_date
        ORDER BY extraction_date;
        """
    )
    return df_match, df_coverage, df_history


st.title("📚 Trending Books — Radar Editorial")
st.caption(
    "Pipeline ponta a ponta: Open Library + Google Books → Silo (S3) → DuckDB → PostgreSQL → dbt → Airflow"
)

available_dates = load_available_dates()
if not available_dates:
    st.warning(
        "Nenhum dado encontrado na camada Gold. Execute a DAG no Airflow primeiro."
    )
    st.stop()

with st.sidebar:
    st.header("Filtros")
    selected_date = st.selectbox("Data do snapshot", options=available_dates, index=0)
    selected_period = st.selectbox(
        "Janela de tendência",
        options=["daily", "weekly", "monthly"],
        format_func=lambda p: {
            "daily": "Diário (Daily)",
            "weekly": "Semanal (Weekly)",
            "monthly": "Mensal (Monthly)",
        }[p],
    )

df_ranking = load_ranking(selected_date, selected_period)

# KPIs no topo
col1, col2, col3, col4 = st.columns(4)
col1.metric("Obras no ranking", len(df_ranking))

avg_rating = df_ranking["rating_avg"].mean()
col2.metric(
    "Nota média (OL)", f"{avg_rating:.2f} ⭐" if pd.notna(avg_rating) else "N/A"
)

avg_pages = df_ranking["page_count"].mean()
col3.metric(
    "Média de páginas", f"{avg_pages:.0f} pág." if pd.notna(avg_pages) else "N/A"
)

for_sale_pct = (df_ranking["saleability"] == "FOR_SALE").mean() * 100
avg_price = df_ranking["retail_price_brl"].mean()
price_label = f"R$ {avg_price:.2f}" if pd.notna(avg_price) else "N/A"
col4.metric("Preço médio (e-books)", price_label, f"{for_sale_pct:.0f}% disponíveis")

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "🏆 Ranking & Tendências",
        "🏷️ Gêneros & Décadas",
        "📖 Avaliações, Páginas & Preços",
        "🛡️ Saúde do Pipeline",
    ]
)

with tab1:
    st.subheader(f"Top {len(df_ranking)} — {selected_period.title()} ({selected_date})")

    profile_counts = (
        df_ranking["trend_profile"]
        .value_counts()
        .reset_index()
        .rename(columns={"count": "obras"})
    )
    fig_profile = px.bar(
        profile_counts,
        x="trend_profile",
        y="obras",
        color="trend_profile",
        title="Hype Passageiro vs. Consistência (Pergunta 6)",
        labels={"trend_profile": "Perfil de Tendência", "obras": "Qtd. de Obras"},
    )
    fig_profile.update_layout(showlegend=False)
    st.plotly_chart(fig_profile, width="stretch")

    st.dataframe(
        df_ranking[
            [
                "rank_position",
                "cover_url",
                "title",
                "authors",
                "publication_decade",
                "page_count",
                "rating_avg",
                "retail_price_brl",
                "trend_profile",
            ]
        ],
        width="stretch",
        hide_index=True,
        column_config={
            "rank_position": st.column_config.NumberColumn("#", width="small"),
            "cover_url": st.column_config.ImageColumn("Capa", width="small"),
            "title": "Título",
            "authors": "Autor(es)",
            "publication_decade": "Década",
            "page_count": st.column_config.NumberColumn("Páginas", format="%d"),
            "rating_avg": st.column_config.NumberColumn("Nota", format="%.2f ⭐"),
            "retail_price_brl": st.column_config.NumberColumn(
                "Preço (BRL)", format="R$ %.2f"
            ),
            "trend_profile": "Perfil",
        },
    )

with tab2:
    df_genres = load_genres(selected_date, selected_period)
    df_genres["posicao_media"] = df_genres["posicao_media"].astype(float)
    col_g1, col_g2 = st.columns(2)

    with col_g1:
        fig_genres = px.bar(
            df_genres.sort_values("obras", ascending=True),
            x="obras",
            y="genre_name",
            orientation="h",
            color="posicao_media",
            color_continuous_scale="Teal_r",
            title="Top Gêneros no Ranking (Pergunta 1)",
            labels={
                "obras": "Obras Únicas",
                "genre_name": "Gênero",
                "posicao_media": "Posição Média",
            },
        )
        fig_genres.update_yaxes(categoryorder="total ascending")
        st.plotly_chart(fig_genres, width="stretch")

    with col_g2:
        decade_counts = (
            df_ranking["publication_decade"]
            .dropna()
            .value_counts()
            .sort_index()
            .reset_index()
            .rename(columns={"count": "obras"})
        )
        fig_decades = px.bar(
            decade_counts,
            x="publication_decade",
            y="obras",
            title="Distribuição por Década de Publicação (Pergunta 2)",
            labels={"publication_decade": "Década", "obras": "Qtd. de Obras"},
        )
        st.plotly_chart(fig_decades, width="stretch")

    df_matrix = load_decade_genre_matrix(selected_date, selected_period)
    if not df_matrix.empty:
        pivot = df_matrix.pivot(
            index="genre_name",
            columns="publication_decade",
            values="obras",
        ).fillna(0)
        pivot = pivot.reindex(sorted(pivot.columns), axis=1)
        fig_heat = px.imshow(
            pivot,
            text_auto=True,
            aspect="auto",
            color_continuous_scale="Blues",
            title="Mapa de Calor: Gênero × Década de Publicação (Pergunta 2)",
            labels={"x": "Década", "y": "Gênero", "color": "Obras"},
        )
        st.plotly_chart(fig_heat, width="stretch")

with tab3:
    df_rated = df_ranking.dropna(subset=["rating_avg", "rating_count"])
    if not df_rated.empty:
        fig_scatter = px.scatter(
            df_rated,
            x="rank_position",
            y="rating_avg",
            size="rating_count",
            color="trend_profile",
            hover_name="title",
            hover_data=["authors", "rating_count", "publication_decade"],
            title="Avaliação (Open Library) × Posição no Ranking (Pergunta 3)",
            labels={
                "rank_position": "Posição no Ranking (1 = topo)",
                "rating_avg": "Nota Média",
                "rating_count": "Qtd. Avaliações",
                "trend_profile": "Perfil",
            },
        )
        st.plotly_chart(fig_scatter, width="stretch")

    col_p1, col_p2 = st.columns(2)
    with col_p1:
        length_order = ["Curto", "Médio", "Longo"]
        length_counts = (
            df_ranking["length_category"]
            .dropna()
            .value_counts()
            .reindex(length_order, fill_value=0)
            .reset_index()
            .rename(columns={"count": "obras"})
        )
        fig_length = px.bar(
            length_counts,
            x="length_category",
            y="obras",
            title="Extensão dos Livros em Alta (Pergunta 4)",
            labels={"length_category": "Faixa de Páginas", "obras": "Qtd. de Obras"},
        )
        st.plotly_chart(fig_length, width="stretch")

    with col_p2:
        price_order = [
            "Gratuito",
            "Até R$ 20",
            "R$ 20–50",
            "Acima de R$ 50",
            "Indisponível",
        ]
        price_counts = (
            df_ranking["price_tier"]
            .value_counts()
            .reindex(price_order, fill_value=0)
            .reset_index()
            .rename(columns={"count": "obras"})
        )
        fig_price = px.bar(
            price_counts,
            x="price_tier",
            y="obras",
            title="Faixa de Preço de E-books no Brasil (Pergunta 5)",
            labels={"price_tier": "Faixa de Preço", "obras": "Qtd. de Obras"},
        )
        st.plotly_chart(fig_price, width="stretch")

    st.caption(
        "Nota: a API do Google Books informa preços apenas para e-books disponíveis "
        "na Google Play Livros (BR). Livros físicos ou indisponíveis aparecem como 'Indisponível'."
    )

with tab4:
    df_match, df_coverage, df_history = load_pipeline_health()

    if not df_coverage.empty:
        cov = df_coverage.iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Catálogo único (dim_books)", int(cov["total_books"]))
        c2.metric("Taxa de Match (Google Books)", f"{cov['pct_matched']}%")
        c3.metric("Cobertura de Páginas", f"{cov['pct_pages']}%")
        c4.metric("Cobertura de ISBN-13", f"{cov['pct_isbn13']}%")

    col_q1, col_q2 = st.columns(2)
    with col_q1:
        fig_match = px.bar(
            df_match,
            x="match_strategy",
            y="obras",
            color="match_confidence",
            title="Auditoria de Match (Open Library ↔ Google Books)",
            labels={
                "match_strategy": "Estratégia",
                "obras": "Obras",
                "match_confidence": "Confiança",
            },
        )
        st.plotly_chart(fig_match, width="stretch")

    with col_q2:
        fig_hist = px.bar(
            df_history,
            x="extraction_date",
            y="snapshots",
            text="obras_unicas",
            title="Histórico de Snapshots Carregados na Camada Gold",
            labels={
                "extraction_date": "Data da Extração",
                "snapshots": "Snapshots (Fato)",
            },
        )
        fig_hist.update_traces(texttemplate="%{text} obras", textposition="outside")
        st.plotly_chart(fig_hist, width="stretch")
