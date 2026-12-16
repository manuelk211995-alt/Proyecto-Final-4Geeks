from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta

db = SQLAlchemy()

class MarketCache(db.Model):
    __tablename__ = 'market_cache'
    id = db.Column(db.Integer, primary_key=True)
    ticker = db.Column(db.String(20), nullable=False)
    data_type = db.Column(db.String(20), nullable=False)  
    response_data = db.Column(db.Text, nullable=False) 
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    def is_expired(self):
        return datetime.utcnow() > self.expires_at
    def serialize(self):
        return {
            "ticker": self.ticker,
            "data_type": self.data_type,
            "response_data": self.response_data,
            "expires_at": self.expires_at.isoformat()
        }



# USUARIO


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean(), default=True)
    full_name = db.Column(db.String(120), nullable=True)
    company = db.Column(db.String(120), nullable=True)
    avatar_url = db.Column(db.String(500), nullable=True)

    wallet = db.relationship("Wallet", back_populates="user", uselist=False)
    favorites = db.relationship("Favorite", back_populates="user")

    def serialize(self):
        return {
            "id": self.id,
            "email": self.email,
            "is_active": self.is_active,
            "full_name": self.full_name,
            "company": self.company,
            "avatar_url": self.avatar_url,
            "wallet": self.wallet.serialize() if self.wallet else None,
            "favorites": [fav.serialize() for fav in self.favorites if fav.serialize() is not None]
        }

# WALLET 

class Wallet(db.Model):
    __tablename__ = 'wallets'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    
    bank_name = db.Column(db.String(80), nullable=False)  
    liquidity = db.Column(db.Float, default=0.0)          
    
    user = db.relationship("User", back_populates="wallet")

    def serialize(self):
        return {
            "id": self.id,
            "bank_name": self.bank_name,
            "liquidity": self.liquidity
        }

# FAVORITOS


class Favorite(db.Model):
    __tablename__ = 'favorites'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    asset_ticker = db.Column(db.String(50), nullable=False) 
    asset_name = db.Column(db.String(120), nullable=False)   
    asset_type = db.Column(db.String(20), nullable=False) 

    user = db.relationship("User", back_populates="favorites")

    def serialize(self):
        return {
            "id": self.id,
            "asset_ticker": self.asset_ticker,
            "asset_name": self.asset_name,
            "asset_type": self.asset_type
        }

# EXTRACTOS BANCARIOS (PDF)


class Statement(db.Model):
    """Extracto bancario subido en PDF y leído con IA."""
    __tablename__ = 'statements'
    __table_args__ = (db.UniqueConstraint('user_id', 'file_hash', name='uq_statement_user_hash'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    # Huella SHA-256 del PDF: si se sube el mismo archivo no se vuelve a llamar a la IA
    file_hash = db.Column(db.String(64), nullable=False)
    file_name = db.Column(db.String(255), nullable=True)
    bank_name = db.Column(db.String(80), nullable=True)
    period_start = db.Column(db.Date, nullable=True)
    period_end = db.Column(db.Date, nullable=True)
    # Dinero en Numeric (no Float) para no perder céntimos por redondeo
    opening_balance = db.Column(db.Numeric(14, 2), nullable=True)
    closing_balance = db.Column(db.Numeric(14, 2), nullable=True)
    # Resultado de la conciliación: "cuadra", "no_cuadra" o "sin_saldos"
    reconciliation_status = db.Column(db.String(20), nullable=False)
    difference = db.Column(db.Numeric(14, 2), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    transactions = db.relationship("Transaction", back_populates="statement",
                                   cascade="all, delete-orphan", order_by="Transaction.date")

    def serialize(self):
        money = lambda v: float(v) if v is not None else None
        return {
            "id": self.id,
            "file_name": self.file_name,
            "bank_name": self.bank_name,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "opening_balance": money(self.opening_balance),
            "closing_balance": money(self.closing_balance),
            "reconciliation_status": self.reconciliation_status,
            "difference": money(self.difference),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "transactions": [t.serialize() for t in self.transactions],
        }


class Transaction(db.Model):
    """Movimiento de un extracto. Importe negativo = gasto, positivo = ingreso."""
    __tablename__ = 'transactions'
    id = db.Column(db.Integer, primary_key=True)
    statement_id = db.Column(db.Integer, db.ForeignKey('statements.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    description = db.Column(db.String(255), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)

    statement = db.relationship("Statement", back_populates="transactions")

    def serialize(self):
        return {
            "id": self.id,
            "date": self.date.isoformat(),
            "description": self.description,
            "amount": float(self.amount),
            "type": "ingreso" if self.amount >= 0 else "gasto",
        }
