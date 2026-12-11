# Job Tracker

## Overview
A web app to track internship applications. Next.js frontend, FastAPI backend,
PostgreSQL database. Deployed for 20 classmates.

## Hardest problem
Duplicate postings from different job boards cluttered the list. I normalised titles
and company names and hashed them into a fingerprint, which removed about 30% of rows.

See also [[Stories#A technical challenge|my technical challenge story]].
