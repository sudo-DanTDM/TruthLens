import getpass

import click

from .extensions import db
from .models import Admin, User


def register(app):
    @app.cli.command("create-admin")
    @click.argument("email")
    def create_admin(email):
        """Give EMAIL administrator rights, creating the account if needed."""
        from .routes.auth import password_problem
        email = email.strip().lower()
        user = User.query.filter_by(email=email).first()
        if not user:
            name = input("Name: ").strip() or "Administrator"
            password = getpass.getpass("Password: ")
            problem = password_problem(password)
            if problem:
                raise click.ClickException(problem)
            if getpass.getpass("Repeat password: ") != password:
                raise click.ClickException("The passwords do not match.")
            user = User(name=name[:80], email=email)
            user.set_password(password)
            db.session.add(user)
        if not user.admin:
            user.admin = Admin()
        db.session.commit()
        click.echo(f"{email} is now an administrator.")
