"""Database queries. Each function takes a Session and never commits: the caller (a use
case in app/services) decides when a unit of work is complete."""
