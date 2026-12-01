from app.modules.gestao_ti.permissions import route_access
from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.modules.piloto_checklists.service import (
    EQUIPE_OCEANO_USER_TYPE,
    PilotoChecklistError,
    build_piloto_checklist_context,
    save_piloto_checklist,
)
from app.shared.access import VEICULOS_SUPERVISOR_USER_TYPES, normalize_role


def _require_piloto():
    if not route_access(current_user, normalize_role(getattr(current_user, 'tipo_usuario', None)) in {'piloto', EQUIPE_OCEANO_USER_TYPE, *VEICULOS_SUPERVISOR_USER_TYPES}):
        abort(403)


def register_routes(bp):
    @bp.route("/piloto/checklists/semanais", methods=["GET", "POST"], endpoint="piloto_checklist_semanal")
    @login_required
    def piloto_checklist_semanal():
        _require_piloto()

        try:
            context = build_piloto_checklist_context(current_user, request.args)
        except PilotoChecklistError as exc:
            flash(str(exc), exc.category)
            return redirect(url_for(exc.redirect_endpoint))
        except Exception as exc:
            db.session.rollback()
            current_app.logger.error("Erro no carregamento dos checklists (GET): %s", exc)
            flash("Erro interno ao carregar dados do checklist. Tente novamente.", "danger")
            return redirect(url_for("main.piloto_os"))

        if request.method == "POST":
            try:
                result = save_piloto_checklist(current_user, request.form)
                if result["urgencias_semanais"]:
                    flash("Checklist salvo com URGÊNCIA · " + " | ".join(result["urgencias_semanais"]), "danger")
                elif result["pendencias_semanais"]:
                    flash(
                        "Checklist salvo com pendências: " + " | ".join(result["pendencias_semanais"]),
                        "warning",
                    )
                else:
                    flash("Checklist semanal salvo com sucesso.", "success")
                return redirect(
                    url_for(
                        "main.piloto_checklist_semanal",
                        veiculo_id=result["veiculo_id"],
                        drone_id=result["drone_id"],
                    )
                )
            except PilotoChecklistError as exc:
                flash(str(exc), exc.category)
                return redirect(url_for(exc.redirect_endpoint))
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Erro ao salvar checklist semanal.")
                flash("Erro interno ao salvar o checklist. Tente novamente.", "danger")

                try:
                    context = build_piloto_checklist_context(current_user, request.args)
                except Exception:
                    return redirect(url_for("main.piloto_os"))

        return render_template("piloto_checklist_semanal.html", **context)
