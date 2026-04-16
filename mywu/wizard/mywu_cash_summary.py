from odoo import models, fields, api, _


class MywuCashSummary(models.TransientModel):
    _name = 'mywu.cash.summary'
    _description = 'Kasa Özeti'

    date = fields.Date(
        string='Tarih', required=True,
        default=fields.Date.context_today,
    )
    total_count = fields.Integer(string='Toplam İşlem', readonly=True)
    send_count = fields.Integer(string='Gönderim', readonly=True)
    payout_count = fields.Integer(string='Ödeme', readonly=True)
    line_ids = fields.One2many(
        'mywu.cash.summary.line', 'summary_id',
        string='Para Birimi Detayları', readonly=True,
    )
    total_profit_loss = fields.Float(
        string='Toplam Kâr/Zarar (TRY)', digits=(16, 2), readonly=True,
    )

    def action_compute(self):
        """Seçilen tarihe göre kasa özetini hesaplar."""
        self.ensure_one()
        Transaction = self.env['mywu.transaction']

        # Sadece tamamlanmış işlemleri al
        transactions = Transaction.search([
            ('date', '=', self.date),
            ('state', '=', 'done'),
        ])

        send_txns = transactions.filtered(lambda t: t.transaction_type == 'send')
        payout_txns = transactions.filtered(lambda t: t.transaction_type == 'payout')

        self.total_count = len(transactions)
        self.send_count = len(send_txns)
        self.payout_count = len(payout_txns)
        self.total_profit_loss = sum(transactions.mapped('profit_loss'))

        # Mevcut satırları temizle
        self.line_ids.unlink()

        # Desteklenen para birimleri
        currency_codes = ['TRY', 'USD', 'EUR', 'GBP', 'CAD', 'CHF', 'RUB']
        Currency = self.env['res.currency']

        lines = []
        for code in currency_codes:
            currency = Currency.search([('name', '=', code)], limit=1)
            if not currency:
                continue

            # Alınan: gönderim işlemlerinde müşteriden bu dövizle alınan
            received = 0.0
            for txn in send_txns:
                for line in txn.line_ids:
                    if line.currency_id == currency:
                        received += line.amount

            # Verilen: ödeme işlemlerinde müşteriye bu dövizle verilen
            given = 0.0
            for txn in payout_txns:
                for line in txn.line_ids:
                    if line.currency_id == currency:
                        given += line.amount

            lines.append((0, 0, {
                'summary_id': self.id,
                'currency_id': currency.id,
                'received_total': received,
                'given_total': given,
                'balance': received - given,
            }))

        self.write({'line_ids': lines})

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mywu.cash.summary',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class MywuCashSummaryLine(models.TransientModel):
    _name = 'mywu.cash.summary.line'
    _description = 'Kasa Özeti Satırı'

    summary_id = fields.Many2one(
        'mywu.cash.summary', string='Özet',
        required=True, ondelete='cascade',
    )
    currency_id = fields.Many2one(
        'res.currency', string='Para Birimi', readonly=True,
    )
    received_total = fields.Float(
        string='Alınan Toplam', digits=(16, 2), readonly=True,
    )
    given_total = fields.Float(
        string='Verilen Toplam', digits=(16, 2), readonly=True,
    )
    balance = fields.Float(
        string='Kalan Bakiye', digits=(16, 2), readonly=True,
    )
