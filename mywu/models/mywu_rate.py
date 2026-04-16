import logging

import requests
from lxml import etree

from odoo import models, fields, api, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

TCMB_URL = 'https://www.tcmb.gov.tr/kurlar/today.xml'

TCMB_CURRENCIES = (
    'USD', 'AUD', 'DKK', 'EUR', 'GBP', 'CHF', 'SEK',
    'CAD', 'KWD', 'NOK', 'SAR', 'JPY', 'BGN', 'RON',
    'RUB', 'IRR', 'CNY', 'PKR', 'QAR',
)


class MywuRate(models.Model):
    _name = 'mywu.rate'
    _description = 'Döviz Kuru'
    _order = 'date desc, currency_id'

    currency_id = fields.Many2one(
        'res.currency', string='Para Birimi', required=True,
    )
    date = fields.Date(
        string='Tarih', required=True,
        default=fields.Date.context_today,
    )
    buy_rate = fields.Float(string='Alış Kuru', digits=(16, 6))
    sell_rate = fields.Float(string='Satış Kuru', digits=(16, 6))
    sell_multiplier = fields.Float(
        string='Satış Çarpanı', digits=(16, 4), default=1.0,
        help='Garanti gibi bankalar TCMB kuruna çarpan uygular. Ör: 1.015 = %1.5 fark.',
    )
    effective_sell_rate = fields.Float(
        string='Efektif Satış', digits=(16, 6),
        compute='_compute_effective_sell_rate', store=True,
    )
    source = fields.Selection(
        [('manual', 'Manuel'), ('tcmb', 'TCMB')],
        string='Kaynak', default='manual', readonly=True,
    )
    company_id = fields.Many2one(
        'res.company', string='Şirket',
        default=lambda self: self.env.company,
    )

    _sql_constraints = [
        (
            'mywu_rate_unique',
            'unique(currency_id, date, company_id)',
            'Bu tarih ve para birimi için zaten bir kur kaydı mevcut.',
        ),
    ]

    def _compute_display_name(self):
        for rec in self:
            if rec.currency_id and rec.date:
                rec.display_name = '%s — %s' % (rec.currency_id.name, rec.date)
            else:
                rec.display_name = _('Yeni')

    @api.depends('sell_rate', 'sell_multiplier')
    def _compute_effective_sell_rate(self):
        for rec in self:
            multiplier = rec.sell_multiplier if rec.sell_multiplier else 1.0
            rec.effective_sell_rate = rec.sell_rate * multiplier

    @api.model
    def get_sell_rate(self, currency_id, target_date=None):
        if not currency_id:
            return 0.0
        if not target_date:
            target_date = fields.Date.context_today(self)
        currency = self.env['res.currency'].browse(currency_id)
        if not currency.exists():
            return 0.0
        if currency.name == 'TRY':
            return 1.0
        rate = self.search([
            ('currency_id', '=', currency_id),
            ('date', '<=', target_date),
        ], order='date desc', limit=1)
        return rate.effective_sell_rate if rate else 0.0

    @api.model
    def get_buy_rate(self, currency_id, target_date=None):
        if not currency_id:
            return 0.0
        if not target_date:
            target_date = fields.Date.context_today(self)
        currency = self.env['res.currency'].browse(currency_id)
        if not currency.exists():
            return 0.0
        if currency.name == 'TRY':
            return 1.0
        rate = self.search([
            ('currency_id', '=', currency_id),
            ('date', '<=', target_date),
        ], order='date desc', limit=1)
        return rate.buy_rate if rate else 0.0

    def action_fetch_tcmb_rates(self):
        try:
            response = requests.get(TCMB_URL, timeout=15)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise UserError(
                _('TCMB kur servisi bağlantı hatası: %s') % str(exc)
            )

        try:
            root = etree.fromstring(response.content)
        except etree.XMLSyntaxError as exc:
            raise UserError(
                _('TCMB kur verisi okunamadı: %s') % str(exc)
            )

        today = fields.Date.context_today(self)
        Currency = self.env['res.currency']
        count = 0

        for node in root.findall('.//Currency'):
            code = node.get('CurrencyCode') or node.get('Kod')
            if not code or code not in TCMB_CURRENCIES:
                continue

            forex_buy = node.findtext('ForexBuying')
            forex_sell = node.findtext('ForexSelling')
            unit_text = node.findtext('Unit')
            if not forex_buy or not forex_sell:
                continue

            try:
                unit = float(unit_text) if unit_text else 1.0
                buy_val = float(forex_buy) / unit
                sell_val = float(forex_sell) / unit
            except (ValueError, ZeroDivisionError):
                continue

            currency = Currency.search([('name', '=', code)], limit=1)
            if not currency:
                continue

            existing = self.search([
                ('currency_id', '=', currency.id),
                ('date', '=', today),
                ('company_id', '=', self.env.company.id),
            ], limit=1)

            vals = {
                'currency_id': currency.id,
                'date': today,
                'buy_rate': buy_val,
                'sell_rate': sell_val,
                'source': 'tcmb',
                'company_id': self.env.company.id,
            }

            if existing:
                existing.write(vals)
            else:
                self.create(vals)
            count += 1

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('TCMB Kur Güncelleme'),
                'message': _('%d para birimi güncellendi.') % count,
                'type': 'success',
                'sticky': False,
            },
        }
