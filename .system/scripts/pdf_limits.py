"""The bank's parsing limits for pypdf.

pypdf stops reading a page's content stream after a fixed number of parsing steps
(`stream_parsing_work_maximum_count`, 2,000,000 in pypdf 6). A designed report can have a page whose
cover art or background drawing is heavier than that, and the page then has no text layer for the
bank, although its text is there. Every program that opens a PDF with pypdf calls
`raise_parsing_limit()` first, so the text layer is read the same way in extraction, page check,
publication and validation.

The limit is raised, not removed: a broken or hostile file still stops. 50,000,000 steps read the
heaviest page seen in the bank so far in a few seconds.

    import pdf_limits; pdf_limits.raise_parsing_limit()
"""

PARSING_WORK_MAXIMUM = 50_000_000


def raise_parsing_limit(maximum=PARSING_WORK_MAXIMUM):
    """Raise pypdf's parsing limit to at least `maximum`; never lower it. Returns the limit in force,
    or None when the pypdf version has no such setting (older versions have no limit to raise)."""
    import pypdf
    if not hasattr(pypdf, 'overwrite_configuration'):
        return None
    current = pypdf.get_configuration().stream_parsing_work_maximum_count
    if current < maximum:
        pypdf.overwrite_configuration(stream_parsing_work_maximum_count=maximum)
    return pypdf.get_configuration().stream_parsing_work_maximum_count
