from odoo import models, fields, api, _
from odoo.exceptions import UserError


class MywuTransaction(models.Model):
    _name = 'mywu.transaction'
    _description = 'WU İşlem'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='İşlem No', readonly=True, copy=False,
        default=lambda self: _('Yeni'),
    )
    transaction_type = fields.Selection(
        [
            ('send', 'Gönderim'),
            ('payout', 'Ödeme'),
        ],
        string='İşlem Tipi', required=True, default='send',
        tracking=True,
    )
    date = fields.Date(
        string='İşlem Tarihi', required=True,
        default=fields.Date.context_today, tracking=True,
    )
    amount = fields.Float(
        string='Ana İşlem Tutarı', digits=(16, 2), required=True,
    )
    currency_id = fields.Many2one(
        'res.currency', string='Ana Para Birimi (WU)',
        required=True, tracking=True,
    )
    wu_commission = fields.Float(
        string='WU Komisyon Tutarı', digits=(16, 2),
    )
    wu_commission_currency_id = fields.Many2one(
        'res.currency', string='Komisyon Para Birimi',
    )
    customer_name = fields.Char(string='Müşteri Adı')
    partner_id = fields.Many2one('res.partner', string='Müşteri')
    description = fields.Text(string='Açıklama / Not')

    line_ids = fields.One2many(
        'mywu.transaction.line', 'transaction_id',
        string='Ödeme Satırları',
    )

    total_required = fields.Float(
        string='Gereken Tutar', digits=(16, 4),
        compute='_compute_totals', store=True,
    )
    total_collected = fields.Float(
        string='Toplam Satır Tutarı', digits=(16, 4),
        compute='_compute_totals', store=True,
    )
    balance_difference = fields.Float(
        string='Fark', digits=(16, 4),
        compute='_compute_totals', store=True,
    )
    balance_status = fields.Selection(
        [
            ('draft', 'Taslak'),
            ('missing', 'Eksik'),
            ('balanced', 'Dengede'),
            ('excess', 'Fazla'),
        ],
        string='Denge Durumu',
        compute='_compute_totals', store=True,
    )
    balance_display = fields.Char(
        string='Durum Açıklaması',
        compute='_compute_totals', store=True,
    )
    remaining_try = fields.Float(
        string='Kalan TRY Karşılığı', digits=(16, 4),
        compute='_compute_remaining_try',
    )
    rate_mode = fields.Char(
        string='Kur Modu', compute='_compute_rate_mode',
    )

    state = fields.Selection(
        [
            ('draft', 'Taslak'),
            ('confirmed', 'Onaylandı'),
            ('done', 'Tamamlandı'),
            ('cancelled', 'İptal'),
        ],
        string='Durum', default='draft', tracking=True, copy=False,
    )

    user_id = fields.Many2one(
        'res.users', string='İşlemi Yapan',
        default=lambda self: self.env.user, tracking=True,
    )
    company_id = fields.Many2one(
        'res.company', string='Şirket',
        default=lambda self: self.env.company,
    )
    profit_loss = fields.Float(
        string='Kâr/Zarar (TRY)', digits=(16, 2),
        compute='_compute_profit_loss', store=True,
    )
    reverse_transaction_id = fields.Many2one(
        'mywu.transaction', string='Ters İşlem', readonly=True, copy=False,
    )
    reversed_by_id = fields.Many2one(
        'mywu.transaction', string='Tersine Çeviren', readonly=True, copy=False,
    )

    @api.depends('transaction_type')
    def _compute_rate_mode(self):
        for rec in self:
            rec.rate_mode = 'Satış' if rec.transaction_type == 'send' else 'Alış'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('Yeni')) == _('Yeni'):
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('mywu.transaction')
                    or _('Yeni')
                )
        return super().create(vals_list)

    def _get_rate(self, currency_id, target_date=None):
        """İşlem tipine göre doğru kuru döndürür: send=satış, payout=alış."""
        RateModel = self.env['mywu.rate']
        if self.transaction_type == 'payout':
            return RateModel.get_buy_rate(currency_id, target_date)
        return RateModel.get_sell_rate(currency_id, target_date)

    @api.depends(
        'amount', 'wu_commission', 'currency_id',
        'wu_commission_currency_id', 'line_ids.main_equivalent',
        'transaction_type',
    )
    def _compute_totals(self):
        for rec in self:
            commission_in_main = rec.wu_commission or 0.0
            if (
                rec.wu_commission_currency_id
                and rec.currency_id
                and rec.wu_commission_currency_id != rec.currency_id
            ):
                comm_rate = rec._get_rate(rec.wu_commission_currency_id.id)
                main_rate = rec._get_rate(rec.currency_id.id)
                if main_rate:
                    commission_in_main = rec.wu_commission * (
                        comm_rate / main_rate
                    )

            rec.total_required = rec.amount + commission_in_main
            rec.total_collected = sum(
                rec.line_ids.mapped('main_equivalent')
            )
            rec.balance_difference = rec.total_required - rec.total_collected

            tolerance = 0.01
            if abs(rec.balance_difference) <= tolerance:
                rec.balance_status = 'balanced'
                rec.balance_display = 'İşlem dengede.'
            elif rec.balance_difference > 0:
                rec.balance_status = 'missing'
                rec.balance_display = (
                    'Eksik: %.4f %s'
                    % (rec.balance_difference, rec.currency_id.name or '')
                )
            else:
                rec.balance_status = 'excess'
                rec.balance_display = (
                    'Fazla: %.4f %s'
                    % (abs(rec.balance_difference), rec.currency_id.name or '')
                )

    @api.depends('balance_difference', 'currency_id', 'transaction_type')
    def _compute_remaining_try(self):
        for rec in self:
            if rec.balance_difference > 0 and rec.currency_id:
                main_rate = rec._get_rate(rec.currency_id.id)
                rec.remaining_try = rec.balance_difference * main_rate
            else:
                rec.remaining_try = 0.0

    @api.depends(
        'line_ids.amount', 'line_ids.system_rate',
        'total_required', 'currency_id', 'transaction_type',
    )
    def _compute_profit_loss(self):
        RateModel = self.env['mywu.rate']
        for rec in self:
            if not rec.currency_id:
                rec.profit_loss = 0.0
                continue
            if rec.transaction_type == 'send':
                # Gönderim: müşteriden TRY aldık (satış kuru), WU'ya döviz gönderdik (alış kuru ile maliyetlendirdik)
                total_received_try = sum(
                    line.amount * line.system_rate for line in rec.line_ids
                )
                main_buy = RateModel.get_buy_rate(rec.currency_id.id)
                total_cost_try = rec.total_required * main_buy
                rec.profit_loss = total_received_try - total_cost_try
            else:
                # Ödeme: WU'dan döviz geldi (satış ile değerlendirdik), müşteriye TRY verdik (alış kuru)
                main_sell = RateModel.get_sell_rate(rec.currency_id.id)
                total_income_try = rec.total_required * main_sell
                total_paid_try = sum(
                    line.amount * line.system_rate for line in rec.line_ids
                )
                rec.profit_loss = total_income_try - total_paid_try

    def action_confirm(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Sadece taslak işlemler onaylanabilir.'))
            if not rec.line_ids:
                raise UserError(_('En az bir ödeme satırı eklemelisiniz.'))
            rec.state = 'confirmed'

    def action_done(self):
        for rec in self:
            if rec.state != 'confirmed':
                raise UserError(
                    _('Sadece onaylanmış işlemler tamamlanabilir.')
                )
            if rec.balance_status != 'balanced':
                raise UserError(
                    _('İşlem dengede değil. Ödeme satırlarını kontrol edin.')
                )
            rec.state = 'done'

    def action_cancel(self):
        for rec in self:
            if rec.state == 'done':
                raise UserError(_('Tamamlanmış işlemler iptal edilemez.'))
            rec.state = 'cancelled'

    def action_reverse(self):
        """Tersine çevir: ters işlem oluşturur."""
        self.ensure_one()
        if self.state != 'done':
            raise UserError(_('Sadece tamamlanmış işlemler tersine çevrilebilir.'))
        if self.reverse_transaction_id:
            raise UserError(_('Bu işlem zaten tersine çevrilmiş.'))

        reverse_type = 'payout' if self.transaction_type == 'send' else 'send'
        reverse_vals = {
            'transaction_type': reverse_type,
            'date': fields.Date.context_today(self),
            'amount': self.amount,
            'currency_id': self.currency_id.id,
            'wu_commission': self.wu_commission,
            'wu_commission_currency_id': self.wu_commission_currency_id.id if self.wu_commission_currency_id else False,
            'customer_name': self.customer_name,
            'partner_id': self.partner_id.id if self.partner_id else False,
            'description': _('Ters işlem: %s') % self.name,
            'reversed_by_id': self.id,
        }
        reverse_lines = []
        for line in self.line_ids:
            reverse_lines.append((0, 0, {
                'currency_id': line.currency_id.id,
                'amount': line.amount,
                'rate_override': line.rate_override,
            }))
        reverse_vals['line_ids'] = reverse_lines
        reverse = self.create(reverse_vals)
        self.reverse_transaction_id = reverse.id

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mywu.transaction',
            'res_id': reverse.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_draft(self):
        for rec in self:
            if rec.state != 'cancelled':
                raise UserError(
                    _('Sadece iptal edilmiş işlemler taslağa alınabilir.')
                )
            rec.state = 'draft'

    def action_add_remaining_try(self):
        self.ensure_one()
        if self.balance_difference <= 0:
            raise UserError(_('Eksik tutar bulunmamaktadır.'))

        try_currency = self.env['res.currency'].search(
            [('name', '=', 'TRY')], limit=1,
        )
        if not try_currency:
            raise UserError(_('TRY para birimi bulunamadı.'))

        RateModel = self.env['mywu.rate']
        main_sell = RateModel.get_sell_rate(self.currency_id.id)
        if not main_sell:
            raise UserError(
                _('Ana para birimi için satış kuru bulunamadı.')
            )

        remaining_try = self.balance_difference * main_sell

        existing_line = self.line_ids.filtered(
            lambda l: l.currency_id == try_currency
        )
        if existing_line:
            existing_line[0].write({'amount': existing_line[0].amount + remaining_try})
            existing_line[0]._update_rates_stored()
        else:
            new_line = self.env['mywu.transaction.line'].create({
                'transaction_id': self.id,
                'currency_id': try_currency.id,
                'amount': remaining_try,
            })
            new_line._update_rates_stored()

    def action_fetch_rates(self):
        self.env['mywu.rate'].action_fetch_tcmb_rates()
        for line in self.line_ids:
            line._update_rates_stored()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Kur Güncelleme'),
                'message': _('TCMB kurları güncellendi ve satırlara uygulandı.'),
                'type': 'success',
                'sticky': False,
            },
        }
