"""
apps/core/management/commands/ensure_eval_staff_user.py

Idempotently provisions or updates a low-privilege staff account
(`is_staff=True, is_superuser=False, is_active=True`) for automated
Chatbot-Engine-Gateway live evaluations (`evals/run_live_evals.py`).

Credentials are read strictly from environment variables (`EVAL_STAFF_USERNAME`,
`EVAL_STAFF_PASSWORD`, optional `EVAL_STAFF_EMAIL`) or explicit CLI flags and
are never hardcoded or logged.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Idempotently create or update the low-privilege staff account "
        "(is_staff=True, is_superuser=False) used by automated Gateway live evals."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--username',
            dest='username',
            default=None,
            help='Eval staff username (defaults to EVAL_STAFF_USERNAME env var).',
        )
        parser.add_argument(
            '--password',
            dest='password',
            default=None,
            help='Eval staff password (defaults to EVAL_STAFF_PASSWORD env var).',
        )
        parser.add_argument(
            '--email',
            dest='email',
            default=None,
            help='Optional eval staff email (defaults to EVAL_STAFF_EMAIL env var).',
        )

    def handle(self, *args, **options):
        username = (options.get('username') or os.environ.get('EVAL_STAFF_USERNAME') or '').strip()
        password = options.get('password') or os.environ.get('EVAL_STAFF_PASSWORD') or ''
        email = (options.get('email') or os.environ.get('EVAL_STAFF_EMAIL') or '').strip()

        if not username:
            raise CommandError(
                'Missing eval staff username. Set EVAL_STAFF_USERNAME or pass --username.'
            )
        if not password:
            raise CommandError(
                'Missing eval staff password. Set EVAL_STAFF_PASSWORD or pass --password.'
            )

        user_model = get_user_model()
        existing = user_model.objects.filter(username=username).first()

        if existing is not None:
            if existing.is_superuser:
                raise CommandError(
                    f"Refusing to modify existing superuser '{username}' as a low-privilege eval account."
                )
            existing.is_staff = True
            existing.is_superuser = False
            existing.is_active = True
            if email:
                existing.email = email
            existing.set_password(password)
            existing.save()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Updated low-privilege eval staff account '{username}' (is_staff=True, is_superuser=False)."
                )
            )
            return

        user = user_model.objects.create_user(
            username=username,
            email=email or f'{username}@eval.local',
            password=password,
            is_staff=True,
            is_superuser=False,
            is_active=True,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Created low-privilege eval staff account '{user.username}' (is_staff=True, is_superuser=False)."
            )
        )
