from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

# "Especially low" = well below the median price of comparable listings
# (same kind and star class, same city, same night), using each listing's latest snapshot.
DEALS_SQL = text(
    """
    WITH latest AS (
        SELECT DISTINCT ON (ps.listing_id)
               l.id AS listing_id, l.name, l.kind, l.star_class, l.url, l.lat, l.lng,
               ps.nightly_price, ps.currency, ps.captured_at
        FROM price_snapshots ps
        JOIN listings l ON l.id = ps.listing_id
        WHERE lower(l.city) = lower(:city)
          AND ps.stay_date = CAST(:stay_date AS date)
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
) -> list[dict]:
    result = session.execute(
        DEALS_SQL,
        {
            "city": city,
            "stay_date": stay_date.isoformat(),
            "min_discount": min_discount,
            "min_peers": min_peers,
            "limit": limit,
        },
    )
    return [dict(row) for row in result.mappings().all()]
