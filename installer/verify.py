"""Compatibility entry point for older installation instructions."""

if __package__:
    from .verify_archive import digest, main, verify
else:
    from verify_archive import digest, main, verify


if __name__ == '__main__':
    main()
