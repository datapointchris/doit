"""life's books as its published `Book` holds them, for the service's tests and the page's development stack.

life-book.schema.json beside this module pins that `Book`, and the scenarios
test checks `CATALOG` against it. docker-compose.dev.yml copies this module
beside web/e2e/service-on-an-invented-week/serve.py, so it imports nothing
outside the standard library.
"""


def book(number: int, finished: str | None) -> dict:
    return {
        'id': number,
        'title': f'Book {number}',
        'author': f'Author {number}',
        'tags': [],
        'ownership': 'owned',
        'progress': 'read' if finished else 'unread',
        'read_finish_date': finished,
    }


# 65 books finished, by year 4, 34, 11 and 16, as life held them on 2026-12-26.
FINISHED = [f'2023-0{1 + n % 9}-10' for n in range(4)] + [f'2024-{1 + n % 12:02d}-12' for n in range(34)]
FINISHED += [f'2025-0{1 + n % 9}-14' for n in range(11)] + [f'2026-{1 + n % 11:02d}-16' for n in range(16)]


def owned_books(count: int) -> list[dict]:
    """``count`` owned books, the first of them finished on the days `FINISHED` names."""
    return [book(number, FINISHED[number] if number < len(FINISHED) else None) for number in range(count)]


# The 2026-12-26 catalog in shape: 323 owned books, 65 finished, so 258 wait on the shelf.
# The three book scenarios in book-scenarios/ read that shelf by 2043, 2039 and 2031.
CATALOG = owned_books(323)
