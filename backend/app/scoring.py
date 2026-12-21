from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

# The synthetic data source. Excluded from results unless explicitly requested.
FIXTURE_SOURCE = "fixture"

# "Especially low" = well below the median price of comparable listings
# (same kind and star class, same city, same night), using each listing's latest snapshot.
# Baselines are computed only from the listings that pass the source filter, so synthetic
# data can never skew the medians that real listings are compared against.
DEALS_SQL = text(
    """
    WITH latest AS (
        SELECT DISTINCT ON (ps.listing_id)
               l.id AS listing_id, l.source, l.name, l.kind, l.star_class, l.url, l.lat, l.lng,
               ps.nightly_price, ps.currency, ps.captured_at
        FROM price_snapshots ps
        JOIN listings l ON l.id = ps.listing_id
        WHERE lower(l.city) = lower(:city)
          AND ps.stay_date = CAST(:stay_date AS date)
          AND (
                (CAST(:source AS text) IS NULL AND l.source <> :excluded_source)
             OR l.source = CAST(:source AS text)
          )
        ORDER BY ps.listing_id, ps.captured_at DESC
    ),
    baseline AS (
        SELECT kind, star_class,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY nightly_price) AS median_price,
               count(*) AS peer_count
        FROM latest
        GROUP BY kind, star_class
    )
    SELECT latest.*,
           baseline.median_price,
           baseline.peer_count,
           round(((baseline.median_price - latest.nightly_price)
                  / baseline.median_price)::numeric, 3) AS pct_below_median
    FROM latest
    JOIN baseline
      ON baseline.kind = latest.kind
     AND baseline.star_class IS NOT DISTINCT FROM latest.star_class
    WHERE baseline.peer_count >= :min_peers
      AND latest.nightly_price < baseline.median_price * (1 - :min_discount)
      -- The filters below apply to the final results only. They must NOT move into the
      -- "latest" CTE, or they would change the medians that every listing is compared against.
      AND (CAST(:kinds_csv AS text) IS NULL
           OR latest.kind = ANY(string_to_array(CAST(:kinds_csv AS text), ',')))
      AND (CAST(:min_star AS integer) IS NULL OR latest.star_class >= CAST(:min_star AS integer))
      AND (CAST(:max_star AS integer) IS NULL OR latest.star_class <= CAST(:max_star AS integer))
      AND (CAST(:max_price AS numeric) IS NULL OR latest.nightly_price <= CAST(:max_price AS numeric))
    ORDER BY pct_below_median DESC
    LIMIT :limit
    """
)


def find_deals(
    session: Session,
    city: str,
    stay_date: date,
    min_discount: float = 0.2,
    min_peers: int = 5,
    limit: int = 20,
    source: str | None = None,
    kinds: list[str] | None = None,
    min_star: int | None = None,
    max_star: int | None = None,
    max_price: float | None = None,
) -> list[dict]:
    """Find listings priced well below comparable ones.

    source=None uses every real source (everything except the synthetic fixture source).
    Pass a source name, including "fixture", to use only that source.

    kinds / min_star / max_star / max_price narrow the results. They are applied after the
    price baselines are computed, so a price cap never changes what counts as "cheap".
    A star filter excludes listings with no star class (such as rentals).
    """
    result = session.execute(
        DEALS_SQL,
        {
            "city": city,
            "stay_date": stay_date.isoformat(),
            "source": source,
            "kinds_csv": ",".join(kinds) if kinds else None,
            "min_star": min_star,
            "max_star": max_star,
            "max_price": max_price,
            "excluded_source": FIXTURE_SOURCE,
            "min_discount": min_discount,
            "min_peers": min_peers,
            "limit": limit,
        },
    )
    return [dict(row) for row in result.mappings().all()]
