# The Vimarsha member site

The Foundation's courses, to replace the member side of the Wix site (vimarshafoundation.org). Made for phones
first. It lives in this repository (`src/vimarsha/`) and shares Agama Mancha's look (`theme.css`), but it is a
separate program with its own accounts: **a member here gets nothing in Agama Mancha**, which stays by invitation.

## Try it

```sh
uv run vimarsha demo                                   # made-up courses
uv run vimarsha add-member "Your Name" you@example.org # prints a one-time link
uv run vimarsha serve                                  # http://127.0.0.1:8793
```

Everything it keeps is in `data/vimarsha/`: `site.db` (members, grants, courses, progress) and `media/` (the
recordings). The repository is public: courses, recordings and members never go into git.

## Who may open what

| A course's `access` | Opens for |
|---|---|
| `free` | any signed-in member |
| `paid` | a member with `course:<slug>`, or with `plan` if the course is `in_plan` |
| `initiates` | a member with `initiate`; others see its title, never its lessons or description |

`uv run vimarsha grant you@example.org plan --days 365` opens something; `revoke` takes it back. Payments, when
they come, only add and end grants. The server checks on every lesson and recording (`store.may_open`,
`courses.locked`); the page only shows what it is told.

## Courses

`uv run vimarsha import course.json` adds or updates one course, or a list. The format is described at the top of
`src/vimarsha/courses.py`; `src/vimarsha/demo.json` is an example. Keep a step's `id` when changing a course:
members' progress is kept under it. Recordings are files in `data/vimarsha/media/`, named in the course.

## Not there yet

Editing courses in the browser, payments, scholarship requests, surveys, discussion, email (invite links are
passed on by hand), the public pages, and the move of members and courses from Wix. Recordings are served from
this machine; a video service may be needed for many viewers at once.
