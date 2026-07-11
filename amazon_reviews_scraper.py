from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from typing import Iterable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-IN,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Connection": "keep-alive",
}


@dataclass
class Review:
    title: str
    rating: str
    author: str
    date: str
    verified: bool
    body: str


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def fetch_html(session: requests.Session, url: str, timeout: int) -> str:
    response = session.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    response.raise_for_status()
    html = response.text

    if "api-services-support@amazon.com" in html or "Enter the characters you see below" in html:
        raise RuntimeError(
            "Amazon returned a bot-check page instead of review content. "
            "Try again later with a valid review page URL from your own browser session."
        )

    return html


def extract_reviews(html: str) -> list[Review]:
    soup = BeautifulSoup(html, "html.parser")
    reviews: list[Review] = []

    for node in soup.select("div[data-hook='review']"):
        title = clean_text(
            node.select_one("a[data-hook='review-title'] span, i[data-hook='review-title'] span")
            .get_text(" ", strip=True)
            if node.select_one("a[data-hook='review-title'] span, i[data-hook='review-title'] span")
            else ""
        )
        rating = clean_text(
            node.select_one("i[data-hook='review-star-rating'] span, i[data-hook='cmps-review-star-rating'] span")
            .get_text(" ", strip=True)
            if node.select_one("i[data-hook='review-star-rating'] span, i[data-hook='cmps-review-star-rating'] span")
            else ""
        )
        author = clean_text(
            node.select_one("span.a-profile-name").get_text(" ", strip=True)
            if node.select_one("span.a-profile-name")
            else ""
        )
        date = clean_text(
            node.select_one("span[data-hook='review-date']").get_text(" ", strip=True)
            if node.select_one("span[data-hook='review-date']")
            else ""
        )
        body = clean_text(
            node.select_one("span[data-hook='review-body'] span, span[data-hook='review-body']")
            .get_text(" ", strip=True)
            if node.select_one("span[data-hook='review-body'] span, span[data-hook='review-body']")
            else ""
        )
        verified = node.select_one("span[data-hook='avp-badge']") is not None

        if body:
            reviews.append(
                Review(
                    title=title,
                    rating=rating,
                    author=author,
                    date=date,
                    verified=verified,
                    body=body,
                )
            )

    return reviews


def find_next_page(html: str, current_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    next_link = soup.select_one("li.a-last a")
    if next_link and next_link.get("href"):
        return urljoin(current_url, next_link["href"])
    return None


def scrape_reviews(
    start_url: str,
    max_pages: int,
    delay_seconds: float,
    timeout: int,
) -> list[Review]:
    session = requests.Session()
    current_url = start_url
    all_reviews: list[Review] = []

    for page_number in range(1, max_pages + 1):
        html = fetch_html(session, current_url, timeout=timeout)
        page_reviews = extract_reviews(html)

        if not page_reviews:
            raise RuntimeError(
                "No reviews were found on the page. Confirm that the URL is an Amazon.in reviews page."
            )

        all_reviews.extend(page_reviews)
        next_url = find_next_page(html, current_url)

        if not next_url:
            break

        current_url = next_url
        if page_number < max_pages:
            time.sleep(delay_seconds)

    return all_reviews


def write_csv(path: str, reviews: Iterable[Review]) -> None:
    fieldnames = ["title", "rating", "author", "date", "verified", "body"]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for review in reviews:
            writer.writerow(asdict(review))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scrape product reviews from Amazon.in")
    parser.add_argument(
        "url",
        help="Amazon.in product review URL, for example https://www.amazon.in/product-reviews/ASIN",
    )
    parser.add_argument("--pages", type=int, default=3, help="Maximum number of review pages to scrape")
    parser.add_argument("--delay", type=float, default=2.0, help="Delay between page requests in seconds")
    parser.add_argument("--timeout", type=int, default=20, help="HTTP timeout in seconds")
    parser.add_argument("--csv", help="Optional output CSV path")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the scraped reviews as JSON instead of plain text",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        reviews = scrape_reviews(
            start_url=args.url,
            max_pages=args.pages,
            delay_seconds=args.delay,
            timeout=args.timeout,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.csv:
        write_csv(args.csv, reviews)

    if args.json:
        print(json.dumps([asdict(review) for review in reviews], ensure_ascii=False, indent=2))
    else:
        for index, review in enumerate(reviews, start=1):
            print(f"Review {index}")
            print(f"Title: {review.title}")
            print(f"Rating: {review.rating}")
            print(f"Author: {review.author}")
            print(f"Date: {review.date}")
            print(f"Verified: {review.verified}")
            print(f"Body: {review.body}")
            print("-" * 80)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())