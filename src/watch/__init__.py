"""The watch: follow what researchers, labs and companies publish.

Sources are blogs (RSS or Atom), arXiv searches, authors (through OpenAlex) and
pages without a feed (watched for new links, or for a change in their text).
Everything they produce lands in the local database; `note` turns the new items
into a dated draft with at most a handful kept and the rest set aside.

Personal data stays in ~/.scout (next to the database): the inbox of pasted
links, the notes, and which post led to which source.
"""
