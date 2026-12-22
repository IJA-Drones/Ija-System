"""Movimentações de drones e controles pelas rotas reais, com SQLite em memória."""
from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from flask import g
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import (
    CentralTiSelecao, Drones, EquipamentoMovimentacao as Movimento, Equipe, Pilotos, Usuario,
)
from app.modules.drones_import.service import _create_urban_drone
from app.modules.equipamentos.service import build_drone_edit_form, get_or_create_manutencao_aberta
from app.modules.gestao_ti.permissions import validate_route_policy
from app.modules.piloto_checklists.service import build_piloto_checklist_context
from app.modules.piloto_os.service import PilotoOsError, _get_valid_os_drone
from app.shared.timezone import current_brazil_date
from tests import test_controles_remotos as fixture


class MovimentacoesTests(unittest.TestCase):
    tearDown = fixture.ControlesTests.tearDown
    login = fixture.ControlesTests.login
    make_team = fixture.ControlesTests.make_team
    payload = fixture.ControlesTests.payload
    create = fixture.ControlesTests.create

    def setUp(self):
        fixture.ControlesTests.setUp(self)
        self.norte, _ = self.make_team('Norte')
        self.sul, self.piloto = self.make_team('Sul')
        self.drone = self.drones[0]
        self.drone.equipe_id = self.norte.id
        db.session.commit()
        # Uma previsão vencida não comprova que o equipamento foi devolvido.
        ontem = current_brazil_date() - timedelta(days=1)
        self.saida = f'{ontem}T07:15'
        self.previsao = f'{ontem}T17:00'
        self.retorno = f'{ontem}T17:30'

    def dados(self, **alteracoes):
        return {
            'versao': '0', 'tipo': 'temporaria', 'destino': f'equipe:{self.sul.id}',
            'responsavel': f'piloto:{self.piloto.id}', 'ocorrido_em': self.saida,
            'previsto_em': self.previsao, 'motivo': 'Substituição',
            'observacoes': 'Empréstimo de um dia', **alteracoes,
        }

    def movimentar(self, equipamento, **alteracoes):
        return self.client.post(f'/equipamentos/{equipamento.id}/movimentar', data=self.dados(**alteracoes))

    def devolver(self, movimento, **alteracoes):
        return self.client.post(f'/equipamentos/{movimento.equipamento_id}/devolver', data={
            'versao': str(movimento.id), 'ocorrido_em': self.retorno,
            'observacoes': 'Conferido no retorno', **alteracoes,
        })

    def historico(self, equipamento):
        return self.client.get(f'/equipamentos/{equipamento.id}/movimentacoes')

    def editar_drone(self, **alteracoes):
        form = {campo: valor if valor is not None else '' for campo, valor in build_drone_edit_form(self.drone).items()}
        form.update(alteracoes)
        return self.client.post(f'/drones/{self.drone.id}/editar', data=form)

    def test_cadastro_na_base_exige_prefeitura_e_preserva_historico_ao_tentar_excluir(self):
        self.login('dev')
        url = '/drones/cadastrar'
        pagina = self.client.get(url)
        self.assertIn('value="base"', pagina.text)
        self.assertIn('Piloto Sul', pagina.text)
        self.assertIn('prefeitura_base_id', pagina.text)
        form = dict(modelo='DJI', renomacao='Reserva', registro_anatel='A', registro_anac='ANAC-BASE',
                    pmd_kg='25', equipe_id='base')
        self.assertEqual(self.client.post(url, data=form).status_code, 200)
        self.assertEqual(Movimento.query.count(), 0)
        self.assertEqual(self.client.post(url, data=dict(form, prefeitura_base_id='1')).status_code, 302)
        drone = Drones.query.filter_by(registro_anac='ANAC-BASE').one()
        evento = Movimento.query.filter_by(equipamento_id=drone.id).one()
        self.assertEqual((drone.prefeitura_id, drone.equipe_id, evento.tipo), (1, None, 'inicial'))
        self.assertTrue(evento.destino['base'])
        self.client.post(f'/drones/{drone.id}/deletar')
        self.assertIsNotNone(db.session.get(Drones, drone.id))
        self.assertEqual(Movimento.query.count(), 1)

    def test_importacao_registra_posicao_inicial_sem_inventar_retiradas(self):
        for nome in ('Base', self.norte.nome_equipe, ''):
            _create_urban_drone(dict(equipe_nome=nome, modelo='DJI', registro_anac='IMP-' + nome,
                                     numero_serie='TESTE-' + nome), 1, user=self.user)
        db.session.commit()
        eventos = Movimento.query.order_by(Movimento.id).all()
        self.assertEqual([m.tipo for m in eventos], ['inicial', 'inicial'])
        self.assertTrue(eventos[0].destino['base'])
        self.assertEqual(eventos[1].destino['equipe_id'], self.norte.id)
        self.assertTrue(all(m.usuario_id == self.user.id for m in eventos))

    def test_edicao_antiga_e_troca_de_controle_nao_desfazem_emprestimo(self):
        controle = self.create(localizacao='Base')
        resposta = self.movimentar(self.drone, controles_ids=[str(controle.id)],
                                   **{f'versao_controle_{controle.id}': '0'})
        self.assertEqual(resposta.status_code, 302)
        atual = Movimento.query.filter_by(equipamento_id=self.drone.id).one()
        self.assertEqual(self.editar_drone(equipe_id=self.norte.id, versao='0').status_code, 200)
        self.assertEqual(self.editar_drone(equipe_id='', versao=str(atual.id)).status_code, 200)
        self.assertEqual(self.drone.equipe_id, self.sul.id)
        url = f'/controles/{controle.id}/editar'
        for campos in ({'drone_id': self.drones[1].id}, {'localizacao': 'Base'}):
            self.assertEqual(self.client.post(url, data={**self.payload(), **campos}).status_code, 200)
        self.assertEqual((controle.drone_id, controle.localizacao), (self.drone.id, self.sul.nome_equipe))
        self.assertEqual(Movimento.query.count(), 2)

    def test_os_e_checklist_acompanham_a_saida_e_retorno(self):
        piloto = self.users['piloto']
        piloto.piloto_id = self.piloto.id
        piloto.prefeitura_id = 1
        self.drone.categoria = 'Monitoramento'
        db.session.commit()
        pedido = SimpleNamespace(equipe_id=self.sul.id)

        def elegivel():
            return _get_valid_os_drone(piloto, pedido, self.drone.id, 'monitoramento', 'drone')

        with self.assertRaises(PilotoOsError):
            elegivel()
        self.assertEqual(self.movimentar(self.drone).status_code, 302)
        self.assertEqual(elegivel(), self.drone)
        self.assertIn(self.drone, build_piloto_checklist_context(piloto, MultiDict())['drones_equipe'])
        self.assertEqual(self.devolver(Movimento.query.one()).status_code, 302)
        with self.assertRaises(PilotoOsError):
            elegivel()
        self.assertNotIn(self.drone, build_piloto_checklist_context(piloto, MultiDict())['drones_equipe'])

    def test_substituicao_e_retorno_no_mesmo_dia_com_apenas_o_controle_selecionado(self):
        controle = self.create(localizacao='Armário 2')
        reserva = self.create(numero_serie='RC-RESERVA', localizacao='Base')
        resposta = self.movimentar(self.drone, controles_ids=[str(controle.id)],
                                   **{f'versao_controle_{controle.id}': '0'})
        self.assertEqual(resposta.status_code, 302)
        saida = Movimento.query.filter_by(equipamento_id=self.drone.id, tipo='temporaria').one()
        filha = Movimento.query.filter_by(movimento_drone_id=saida.id).one()
        self.assertEqual(filha.equipamento_id, controle.id)
        self.assertEqual((saida.origem['equipe_id'], saida.destino['equipe_id']), (self.norte.id, self.sul.id))
        self.assertEqual((saida.usuario_id, saida.prefeitura_id), (self.user.id, 1))
        self.assertEqual(saida.ocorrido_em, datetime.fromisoformat(self.saida))
        self.assertEqual(saida.previsto_em, datetime.fromisoformat(self.previsao))
        self.assertIn('Devolução vencida', self.historico(self.drone).text)
        self.assertEqual(self.drone.equipe_id, self.sul.id)
        self.assertIsNone(controle.equipe_id)
        self.assertEqual(self.devolver(filha).status_code, 200)
        self.assertEqual(Movimento.query.filter_by(tipo='devolucao').count(), 0)

        self.assertEqual(self.devolver(saida).status_code, 302)
        devolucao = Movimento.query.filter_by(saida_id=saida.id).one()
        retorno_controle = Movimento.query.filter_by(saida_id=filha.id).one()
        self.assertEqual(retorno_controle.movimento_drone_id, devolucao.id)
        self.assertEqual(devolucao.ocorrido_em, datetime.fromisoformat(self.retorno))
        self.assertEqual(self.drone.equipe_id, self.norte.id)
        self.assertEqual(controle.drone_id, self.drone.id)
        self.assertIsNone(controle.equipe_id)
        self.assertEqual(controle.localizacao, 'Armário 2')
        self.assertEqual(reserva.localizacao, 'Base')
        self.assertEqual(Movimento.query.filter_by(equipamento_id=reserva.id).count(), 0)

    def test_historico_preserva_nomes_e_notas_apos_edicoes_e_escapa_html(self):
        nota = 'Saída técnica <b>vidro</b>'
        self.assertEqual(self.movimentar(self.drone, observacoes=nota).status_code, 302)
        saida = Movimento.query.filter_by(tipo='temporaria').one()
        self.assertEqual(self.devolver(saida).status_code, 302)
        self.piloto.nome_piloto = 'Nome alterado'
        self.sul.nome_equipe = 'Equipe renomeada'
        db.session.commit()
        pagina = self.historico(self.drone)
        self.assertEqual(pagina.status_code, 200)
        for texto in ('Piloto Sul', 'Equipe Sul', 'Conferido no retorno', '&lt;b&gt;vidro&lt;/b&gt;'):
            self.assertIn(texto, pagina.text)
        self.assertNotIn('<b>vidro</b>', pagina.text)
        self.assertEqual(saida.observacoes, nota)
        self.assertEqual(Movimento.query.filter_by(saida_id=saida.id).one().observacoes, 'Conferido no retorno')

    def test_filtros_distinguem_pendencia_vencimento_e_retorno_confirmado(self):
        amanha = current_brazil_date() + timedelta(days=1)
        self.assertEqual(self.movimentar(self.drone).status_code, 302)
        self.assertEqual(self.movimentar(self.drones[1], previsto_em=f'{amanha}T17:00').status_code, 302)
        pendentes = self.client.get('/equipamentos/drones?movimentacao=pendentes').text
        self.assertIn(self.drone.numero_serie, pendentes)
        self.assertIn(self.drones[1].numero_serie, pendentes)
        self.assertNotIn(self.drones[2].numero_serie, pendentes)
        vencidas = self.client.get('/equipamentos/drones?movimentacao=vencidas').text
        self.assertIn(self.drone.numero_serie, vencidas)
        self.assertNotIn(self.drones[1].numero_serie, vencidas)
        saida = Movimento.query.filter_by(equipamento_id=self.drone.id, tipo='temporaria').one()
        self.assertEqual(self.devolver(saida).status_code, 302)
        self.assertNotIn(self.drone.numero_serie, self.client.get('/equipamentos/drones?movimentacao=pendentes').text)

    def test_renomear_equipe_atualiza_posicao_sem_reescrever_evento(self):
        self.assertEqual(self.movimentar(self.drone, tipo='definitiva', previsto_em='').status_code, 302)
        self.sul.nome_equipe = 'Equipe Leste'
        db.session.commit()
        pagina = self.historico(self.drone)
        self.assertEqual(pagina.status_code, 200)
        atual, eventos = pagina.text.split('Movimentações registradas', 1)
        self.assertIn('Equipe Leste', atual)
        self.assertNotIn('Equipe Sul', atual)
        self.assertIn('Equipe Sul', eventos)
        self.assertEqual(Movimento.query.one().destino['local'], 'Equipe Sul')

    def test_edicao_legada_nao_transfere_drone_em_manutencao_mesmo_ao_trocar_status(self):
        self.drone.status = 'Em Manutenção'
        ordem = get_or_create_manutencao_aberta(self.drone, user=self.user)
        db.session.commit()
        for status in ('Em Manutenção', 'Ativo'):
            with self.subTest(status=status):
                resposta = self.editar_drone(equipe_id=self.sul.id, status=status, versao='0')
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual((self.drone.equipe_id, self.drone.status), (self.norte.id, 'Em Manutenção'))
                self.assertEqual(ordem.status, 'aberta')
                self.assertEqual(Movimento.query.count(), 0)

    def test_edicao_de_outros_campos_preserva_vinculo_existente_com_equipe_desativada(self):
        self.assertEqual(self.movimentar(self.drone, tipo='definitiva', previsto_em='').status_code, 302)
        versao = str(Movimento.query.one().id)
        self.sul.ativa = False
        db.session.commit()
        resposta = self.editar_drone(renomacao='Identificação revisada', versao=versao)
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(self.drone.renomacao, 'Identificação revisada')
        self.assertEqual(self.drone.equipe_id, self.sul.id)
        self.assertEqual(Movimento.query.count(), 1)

    def test_equipe_com_drone_alocado_nao_pode_ser_excluida(self):
        self.assertEqual(self.movimentar(self.drone, tipo='definitiva', previsto_em='').status_code, 302)
        equipe_id = self.sul.id
        self.login('dev')
        resposta = self.client.post(f'/equipes/{equipe_id}/deletar')
        self.assertEqual(resposta.status_code, 302)
        db.session.expire_all()
        self.assertIsNotNone(db.session.get(Equipe, equipe_id))
        self.assertEqual(self.drone.equipe_id, equipe_id)
        self.assertEqual(Movimento.query.one().destino['equipe_id'], equipe_id)

    def test_controle_avulso_com_supervisor_e_piloto_sem_equipe_de_mesmo_id(self):
        supervisor = Usuario(nome_uvis='Supervisão Avulsa', login='supervisor_teste', senha_hash='test-only',
                             tipo_usuario='sup_veiculos', prefeitura_id=1)
        db.session.add(supervisor)
        db.session.flush()
        piloto = Pilotos(id=supervisor.id, nome_piloto='Piloto avulso', prefeitura_id=1)
        db.session.add(piloto)
        db.session.commit()
        controle = self.create(localizacao='Base', observacoes='Nota de cadastro')
        pagina = self.client.get(f'/equipamentos/{controle.id}/movimentar')
        self.assertEqual(pagina.status_code, 200)
        self.assertIn(f'supervisor:{supervisor.id}', pagina.text)
        self.assertIn(f'piloto:{piloto.id}', pagina.text)
        resposta = self.movimentar(controle, destino='responsavel', responsavel=f'supervisor:{supervisor.id}')
        self.assertEqual(resposta.status_code, 302)
        saida = Movimento.query.filter_by(equipamento_id=controle.id, tipo='temporaria').one()
        self.assertIn(supervisor.nome_uvis, self.historico(controle).text)
        self.assertEqual(self.devolver(saida).status_code, 302)
        self.assertEqual(controle.observacoes, 'Nota de cadastro')
        self.assertEqual((controle.drone_id, controle.equipe_id), (self.drone.id, None))
        self.assertEqual(Movimento.query.filter_by(equipamento_id=self.drone.id).count(), 0)
        self.assertEqual(self.drone.equipe_id, self.norte.id)
        resposta = self.movimentar(self.drone, destino='responsavel', responsavel=f'piloto:{piloto.id}')
        self.assertEqual(resposta.status_code, 302)
        self.assertIsNone(self.drone.equipe_id)
        self.assertIn(piloto.nome_piloto, self.historico(self.drone).text)

    def test_supervisor_com_cadastro_de_piloto_aparece_uma_vez_e_dentro_da_prefeitura(self):
        supervisor = Usuario(nome_uvis='Supervisão local', login='sup_local', senha_hash='test-only',
                             tipo_usuario='sup_veiculo', prefeitura_id=1, codigo_setor=str(self.sul.id),
                             piloto=Pilotos(nome_piloto='Cadastro auxiliar', prefeitura_id=1))
        externo = Usuario(nome_uvis='Supervisão externa', login='sup_externo', senha_hash='test-only',
                          tipo_usuario='sup_veiculos', prefeitura_id=2, codigo_setor=str(self.sul.id))
        db.session.add_all([supervisor, externo])
        db.session.commit()
        pagina = self.client.get(f'/equipamentos/{self.drone.id}/movimentar')
        self.assertEqual(pagina.status_code, 200)
        self.assertIn(f'supervisor:{supervisor.id}', pagina.text)
        self.assertNotIn(f'piloto:{supervisor.piloto_id}', pagina.text)
        self.assertNotIn(externo.nome_uvis, pagina.text)
        self.assertEqual(self.movimentar(self.drone, responsavel=f'supervisor:{externo.id}').status_code, 200)
        self.assertEqual(Movimento.query.count(), 0)

    def test_base_preserva_prefeitura_legada_sem_criar_equipe_operacional(self):
        self.drone.prefeitura_id = None
        db.session.commit()
        resposta = self.movimentar(self.drone, tipo='definitiva', destino='base', responsavel='',
                                   previsto_em='', motivo='Transferência')
        self.assertEqual(resposta.status_code, 302)
        evento = Movimento.query.filter_by(tipo='definitiva').one()
        self.assertEqual((self.drone.equipe_id, self.drone.prefeitura_id), (None, 1))
        self.assertEqual(Equipe.query.count(), 2)
        self.assertIn('Base', self.historico(self.drone).text)
        self.assertEqual(self.devolver(evento).status_code, 200)
        self.assertIsNone(Movimento.query.filter_by(saida_id=evento.id).first())

    def test_rejeita_segunda_saida_devolucao_antecipada_e_reenvio(self):
        self.assertEqual(self.movimentar(self.drone).status_code, 302)
        saida = Movimento.query.filter_by(tipo='temporaria').one()
        self.assertEqual(self.movimentar(self.drone, versao=str(saida.id), destino='responsavel').status_code, 200)
        self.assertEqual(self.devolver(saida, ocorrido_em=self.saida[:11] + '06:00').status_code, 200)
        self.assertEqual(self.drone.equipe_id, self.sul.id)
        self.assertEqual(self.devolver(saida).status_code, 302)
        self.assertEqual(self.devolver(saida).status_code, 200)
        nova = dict(ocorrido_em=self.retorno, previsto_em=self.retorno[:11] + '19:00')
        self.assertEqual(self.movimentar(self.drone, **nova).status_code, 200)
        self.assertEqual(Movimento.query.filter_by(tipo='temporaria').count(), 1)
        self.assertEqual(Movimento.query.filter_by(tipo='devolucao').count(), 1)
        self.assertEqual(self.drone.equipe_id, self.norte.id)
        devolucao = Movimento.query.filter_by(saida_id=saida.id).one()
        self.assertEqual(self.movimentar(self.drone, versao=str(devolucao.id), **nova).status_code, 302)

    def test_controle_desatualizado_ou_de_outro_drone_cancela_toda_a_saida(self):
        controle = self.create()
        estranho = self.create(numero_serie='RC-OUTRO', drone_id=str(self.drones[1].id))
        for item, versao in ((controle, '999'), (estranho, '0')):
            with self.subTest(controle=item.id):
                resposta = self.movimentar(self.drone, controles_ids=[str(item.id)],
                                           **{f'versao_controle_{item.id}': versao})
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(Movimento.query.count(), 0)
                self.assertEqual(self.drone.equipe_id, self.norte.id)

    def test_devolucao_para_base_com_controle_se_equipe_de_origem_foi_desativada(self):
        controle = self.create(localizacao='Armário 2')
        resposta = self.movimentar(self.drone, controles_ids=[str(controle.id)],
                                   **{f'versao_controle_{controle.id}': '0'})
        self.assertEqual(resposta.status_code, 302)
        saida = Movimento.query.filter_by(equipamento_id=self.drone.id, tipo='temporaria').one()
        self.norte.ativa = False
        db.session.commit()
        self.assertEqual(self.devolver(saida).status_code, 200)
        self.assertEqual(Movimento.query.filter_by(tipo='devolucao').count(), 0)
        self.assertEqual(self.devolver(saida, retorno_base='1').status_code, 302)
        devolucoes = Movimento.query.filter_by(tipo='devolucao').all()
        self.assertEqual({m.equipamento_id for m in devolucoes}, {self.drone.id, controle.id})
        self.assertTrue(all(m.destino['base'] for m in devolucoes))
        self.assertIsNone(self.drone.equipe_id)
        self.assertEqual(controle.localizacao, 'Base')

    def test_equipes_nao_recebem_itens_inativos_ou_com_manutencao_aberta(self):
        controle = self.create(status='Inativo')
        resposta = self.movimentar(self.drone, controles_ids=[str(controle.id)],
                                   **{f'versao_controle_{controle.id}': '0'})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.drone.equipe_id, self.norte.id)
        self.assertEqual(Movimento.query.count(), 0)
        ordem = get_or_create_manutencao_aberta(self.drone, user=self.user)
        db.session.commit()
        self.assertEqual(self.movimentar(self.drone).status_code, 200)
        self.assertEqual(ordem.status, 'aberta')
        self.assertEqual(Movimento.query.count(), 0)

    def test_campos_invalidos_nao_geram_evento_nem_alteram_a_equipe(self):
        for dados in (
            {'tipo': 'devolucao'}, {'destino': 'desconhecido'}, {'responsavel': ''},
            {'responsavel': f'supervisor:{self.user.id}'}, {'ocorrido_em': 'inválido'},
            {'previsto_em': ''}, {'previsto_em': self.saida}, {'motivo': ''},
            {'observacoes': 'x' * 2001},
        ):
            with self.subTest(campos=list(dados)):
                self.assertEqual(self.movimentar(self.drone, **dados).status_code, 200)
                self.assertEqual(Movimento.query.count(), 0)
                self.assertEqual(self.drone.equipe_id, self.norte.id)

    def test_escopo_por_equipe_e_prefeitura_mesmo_com_identificadores_forjados(self):
        equipe, piloto = self.make_team('Externa', tenant=2)
        self.assertEqual(self.historico(self.drones[3]).status_code, 404)
        self.assertEqual(self.movimentar(self.drones[3]).status_code, 404)
        self.assertEqual(self.movimentar(self.battery).status_code, 404)
        with patch('app.shared.access.central_ti_team_ids', return_value=[self.sul.id]):
            self.assertEqual(self.historico(self.drone).status_code, 404)
            self.assertEqual(self.movimentar(self.drone).status_code, 404)
        for perfil in ('manutencao', 'dev'):
            self.login(perfil)
            self.assertEqual(self.movimentar(self.drone, destino=f'equipe:{equipe.id}').status_code, 200)
            self.assertEqual(self.movimentar(self.drone, responsavel=f'piloto:{piloto.id}').status_code, 200)
            self.assertEqual(Movimento.query.count(), 0)
            self.assertEqual(self.drone.equipe_id, self.norte.id)

    def test_perfil_de_consulta_nao_movimenta_nem_devolve(self):
        self.assertEqual(self.movimentar(self.drone).status_code, 302)
        saida = Movimento.query.filter_by(tipo='temporaria').one()
        CentralTiSelecao.query.filter_by(perfil_codigo='manutencao', codigo='prefeitura.equipamentos.editar').delete()
        db.session.commit()
        g.pop('_central_ti_permissions', None)
        self.assertFalse(validate_route_policy(self.app))
        self.assertEqual(self.historico(self.drone).status_code, 200)
        self.assertEqual(self.movimentar(self.drones[1]).status_code, 403)
        self.assertEqual(self.devolver(saida).status_code, 403)
        self.assertEqual(Movimento.query.filter_by(tipo='devolucao').count(), 0)

    def test_csrf_e_autenticacao(self):
        self.app.config['CSRF_PROTECTION_ENABLED'] = True
        pagina = self.client.get(f'/equipamentos/{self.drone.id}/movimentar')
        self.assertIn('name="_csrf_token"', pagina.text)
        self.assertEqual(self.movimentar(self.drone).status_code, 403)
        with self.client.session_transaction() as sessao:
            token = sessao['_ija_csrf']
        self.assertEqual(self.movimentar(self.drone, _csrf_token=token).status_code, 302)
        with self.client.session_transaction() as sessao:
            sessao.clear()
        self.assertIn('/login', self.historico(self.drone).location)
