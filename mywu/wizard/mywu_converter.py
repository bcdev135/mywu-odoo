from odoo import models, fields, api, _
from odoo.exceptions import UserError


class MywuConverter(models.TransientModel):
    _name = 'mywu.converter'
    _description = 'Döviz Çevirici'

    from_currency_id = fields.Many2one(
        'res.currency', string='Kaynak Para Birimi', required=True,
    )
    to_currency_id = fields.Many2one(
        'res.currency', string='Hedef Para Birimi', required=True,
    )
    amount = fields.Float(
        string='Tutar', digits=(16, 4), required=True,
    )
    rate_type = fields.Selection(
        [('sell', 'Satış Kuru'), ('buy', 'Alış Kuru')],
        string='Kur Tipi', default='sell', required=True,
    )
    manual_rate = fields.Float(
        string='Manuel Kur (Opsiyonel)', digits=(16, 6),
        help='Boş bırakılırsa sistem kuru kullanılır.',
    )
    result = fields.Float(
        string='Sonuç', digits=(16, 4), readonly=True,
    )
    rate_used = fields.Float(
        string='Kullanılan Kur', digits=(16, 6), readonly=True,
    )
    # WU dışı döviz alım/satım kaydı
    customer_name = fields.Char(string='Müşteri Adı (Opsiyonel)')
    description = fields.Text(string='Açıklama / Not')

    @api.onchange('from_currency_id')
    def _onchange_from_currency(self):
        """TRY kaynak ise otomatik SATIŞ kuru seç."""
        try_currency = self.env['res.currency'].search(
            [('name', '=', 'TRY')], limit=1,
        )
        if try_currency and self.from_currency_id == try_currency:
            self.rate_type = 'sell'

    def action_convert(self):
        self.ensure_one()
        RateModel = self.env['mywu.rate']

        if self.manual_rate:
            rate = self.manual_rate
        else:
            if self.rate_type == 'buy':
                from_rate = RateModel.get_buy_rate(self.from_currency_id.id)
                to_rate = RateModel.get_buy_rate(self.to_currency_id.id)
            else:
                from_rate = RateModel.get_sell_rate(self.from_currency_id.id)
                to_rate = RateModel.get_sell_rate(self.to_currency_id.id)

            if not from_rate or not to_rate:
                raise UserError(
                    _('Seçilen para birimleri için kur bilgisi bulunamadı. '
                      'Lütfen önce kurları güncelleyin.')
                )
            rate = from_rate / to_rate

        self.write({
            'rate_used': rate,
            'result': self.amount * rate,
        })

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mywu.converter',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_record_fx_trade(self):
        """WU dışı döviz alım/satım kaydı oluşturur."""
        self.ensure_one()
        if not self.result:
            raise UserError(_('Önce çevirme işlemi yapınız.'))

        # Döviz alım/satım olarak send işlemi oluştur
        transaction_vals = {
            'transaction_type': 'send',
            'date': fields.Date.context_today(self),
            'amount': self.amount,
            'currency_id': self.from_currency_id.id,
            'customer_name': self.customer_name or '',
            'description': _('WU Dışı Döviz İşlemi - %s') % (self.description or ''),
            'line_ids': [(0, 0, {
                'currency_id': self.to_currency_id.id,
                'amount': self.result,
            })],
        }
        transaction = self.env['mywu.transaction'].create(transaction_vals)

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mywu.transaction',
            'res_id': transaction.id,
            'view_mode': 'form',
            'target': 'current',
        }
