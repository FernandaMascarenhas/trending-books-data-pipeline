import duckdb

from trending_books_data_pipeline.common.config import SiloSettings


def configure_s3(conn: duckdb.DuckDBPyConnection, settings: SiloSettings) -> None:
    raw_endpoint = (settings.endpoint_url or "").strip()
    use_ssl = (not raw_endpoint) or raw_endpoint.startswith("https://")
    endpoint = raw_endpoint.removeprefix("https://").removeprefix("http://")

    key_id = settings.root_user.replace("'", "''")
    secret = settings.root_password.get_secret_value().replace("'", "''")

    clauses = [
        "TYPE S3",
        f"KEY_ID '{key_id}'",
        f"SECRET '{secret}'",
        "URL_STYLE 'path'",
        f"USE_SSL {'true' if use_ssl else 'false'}",
    ]
    if endpoint:
        safe_endpoint = endpoint.replace("'", "''")
        clauses.append(f"ENDPOINT '{safe_endpoint}'")

    conn.execute("INSTALL httpfs; LOAD httpfs;")
    conn.execute(f"CREATE OR REPLACE SECRET silo_secret ({', '.join(clauses)});")
