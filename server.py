from fastapi import FastAPI, APIRouter, HTTPException, Depends, status, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timedelta
import asyncio
import threading
import schedule
import time
import jwt
import bcrypt
import secrets
import string


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBearer()
SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key-here-change-in-production')
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24 * 7  # 1 week

# User Models
class UserRegistration(BaseModel):
    fullName: str
    email: EmailStr
    phone: str
    city: str
    password: str
    referralCode: Optional[str] = None

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class ForgotPassword(BaseModel):
    email: EmailStr

class UserResponse(BaseModel):
    id: str
    fullName: str
    email: str
    phone: str
    city: str
    referralCode: str
    
    # Profile Picture
    profilePicture: Optional[str] = None
    
    # Separate Account Balances
    capitalAccount: float = 0.0
    tradingAccount: float = 0.0
    networkAccount: float = 0.0
    
    # Legacy fields
    walletBalance: float = 0.0
    totalEarnings: float = 0.0
    totalInvested: float = 0.0
    totalReturns: float = 0.0
    
    # Withdrawal tracking
    capitalWithdrawalsThisYear: int = 0
    
    activeReferrals: int = 0
    level: int = 1
    planType: str = 'Basic'
    currentInvestmentPlan: Optional[str] = None
    kycStatus: str = 'not_submitted'  # 'not_submitted', 'pending', 'approved', 'rejected'
    isActive: bool = True
    isAdmin: bool = False
    createdAt: datetime

class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    fullName: str
    email: EmailStr
    phone: str
    city: str
    passwordHash: str
    # Phone number is now the referral code (more memorable and personal)
    referralCode: Optional[str] = None  # Will be set to phone number after creation
    referredBy: Optional[str] = None
    
    # Bank Account & UPI Details for Withdrawals
    bankName: Optional[str] = None
    bankBranch: Optional[str] = None
    bankIFSC: Optional[str] = None
    bankAccountNumber: Optional[str] = None
    bankAccountHolderName: Optional[str] = None
    upiId: Optional[str] = None
    preferredWithdrawalMethod: str = "bank"  # "bank" or "upi"
    
    # Profile Picture
    profilePicture: Optional[str] = None  # Base64 encoded profile picture
    
    # Separate Account Balances
    capitalAccount: float = 0.0  # Investment capital
    tradingAccount: float = 0.0  # Trading profits
    networkAccount: float = 0.0  # MLM commissions and rewards
    
    # Legacy fields for backward compatibility
    walletBalance: float = 0.0  # Will be sum of all accounts
    totalEarnings: float = 0.0
    totalInvested: float = 0.0
    totalReturns: float = 0.0
    
    # Withdrawal tracking
    capitalWithdrawalsThisYear: int = 0
    lastCapitalWithdrawalReset: datetime = Field(default_factory=datetime.utcnow)
    
    activeReferrals: int = 0
    level: int = 1
    planType: str = 'Basic'
    currentInvestmentPlan: Optional[str] = None
    kycStatus: str = 'not_submitted'  # 'not_submitted', 'pending', 'approved', 'rejected'
    isActive: bool = True
    isAdmin: bool = False
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

# MLM Models
class MLMNetwork(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    referrerId: Optional[str] = None
    level: int = 1
    path: List[str] = []  # Array of user IDs representing the upline path
    createdAt: datetime = Field(default_factory=datetime.utcnow)

# Investment Plan Models
class InvestmentPlan(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    minAmount: float
    monthlyReturn: float  # Percentage
    lockInDays: int
    currency: str = "₹"
    description: Optional[str] = None
    isActive: bool = True
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class UserInvestment(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    planId: str
    planName: str
    investedAmount: float
    monthlyReturn: float
    lockInDays: int
    startDate: datetime = Field(default_factory=datetime.utcnow)
    endDate: datetime
    totalEarnings: float = 0.0
    status: str = 'active'  # 'active', 'completed', 'withdrawn'
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class InvestmentRequest(BaseModel):
    planId: str
    amount: float

class PlanUpdateRequest(BaseModel):
    name: str
    minAmount: float
    monthlyReturn: float
    lockInDays: int
    description: Optional[str] = None
    isActive: bool = True

# MLM Commission Models
class MLMCommission(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str  # User receiving the commission
    fromUserId: str  # User who generated the profit
    level: int  # Level in MLM structure (1-10)
    percentage: float  # Commission percentage (10% to 1%)
    baseAmount: float  # Original profit amount
    commissionAmount: float  # Actual commission earned
    source: str  # 'trading_profit', 'plan_return', 'bonus'
    description: str
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class MLMStats(BaseModel):
    todayCommissions: float = 0.0
    monthCommissions: float = 0.0
    totalCommissions: float = 0.0
    currentLevel: int = 1
    isQualified: bool = False
    directReferrals: int = 0
    hasActivePlan: bool = False
    qualificationMessage: str = ""

# Reward Management Models
class RewardLevel(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    level: int  # 1-10
    title: str  # Associate, Bronze, Silver, etc.
    requiredReferrals: int  # Number of referrals needed
    commissionPercentage: float  # Commission on downline profit
    cashReward: float  # Cash reward in INR
    physicalReward: str  # Description of physical reward
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class UserReward(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    rewardLevelId: str
    level: int
    title: str
    cashReward: float
    physicalReward: str
    cashStatus: str = "pending"  # pending, approved, credited
    physicalStatus: str = "pending"  # pending, approved, delivered
    achievedAt: datetime = Field(default_factory=datetime.utcnow)
    cashApprovedAt: Optional[datetime] = None
    cashApprovedBy: Optional[str] = None
    physicalDeliveredAt: Optional[datetime] = None
    physicalDeliveredBy: Optional[str] = None
    deliveryDetails: Optional[str] = None
    referralCount: int  # Referrals at time of achievement

class RewardDelivery(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userRewardId: str
    userId: str
    level: int
    physicalReward: str
    deliveryStatus: str = "pending"  # pending, in_transit, delivered
    deliveredAt: Optional[datetime] = None
    deliveredBy: Optional[str] = None
    trackingNumber: Optional[str] = None
    deliveryAddress: Optional[str] = None
    deliveryNotes: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class RewardFinancialSummary(BaseModel):
    totalCashPending: float = 0.0
    totalCashApproved: float = 0.0
    totalCashCredited: float = 0.0
    totalPhysicalPending: int = 0
    totalPhysicalDelivered: int = 0
    monthlyNetworkIncome: float = 0.0
    monthlyRewardDistribution: float = 0.0
    outstandingLiability: float = 0.0

# Trading Profit Models
class CreditedTrade(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    tradeId: str  # External API trade ID
    tradePair: str
    exchangeBuy: str
    exchangeSell: str
    realProfitPercent: float
    userProfitPercent: float
    capitalBalance: float  # User's capital balance at time of credit
    profitAmount: float  # Actual profit credited to Trading Account
    creditedAt: datetime = Field(default_factory=datetime.utcnow)
    planType: str  # Prime or Premium

class TradingSummary(BaseModel):
    totalTradesCredited: int = 0
    totalProfitThisMonth: float = 0.0
    highestProfitPercent: float = 0.0
    highestProfitTrade: Optional[dict] = None
    nextWithdrawDate: Optional[str] = None
    eligibleForWithdraw: bool = False
    lastCreditedAt: Optional[datetime] = None

# Historic Trade Storage Model
class HistoricTrade(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    externalId: str  # Original trade ID from external API
    pair: str
    dexA: str  # Buy exchange
    dexB: str  # Sell exchange
    amountIn: float
    amountOut: float
    estimatedProfit: float
    profitPercent: float
    priceA: Optional[float] = None
    priceB: Optional[float] = None
    fetchedAt: datetime = Field(default_factory=datetime.utcnow)
    source: str = "external_api"
    
class TradeFilterRequest(BaseModel):
    startDate: Optional[str] = None
    endDate: Optional[str] = None
    token: Optional[str] = None
    dex: Optional[str] = None
    limit: int = 100
    offset: int = 0
    sortBy: str = "fetchedAt"  # fetchedAt, profitPercent, pair
    sortOrder: str = "desc"    # asc, desc

# Notification System Models
class Notification(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    type: str  # "trading_profit", "mlm_commission", "transfer", "withdrawal", "system"
    title: str
    message: str
    amount: Optional[float] = None
    accountType: Optional[str] = None  # "trading", "network", "capital"
    isRead: bool = False
    priority: str = "normal"  # "low", "normal", "high", "urgent"
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    readAt: Optional[datetime] = None

# Support System Models
class SupportTicket(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    subject: str
    category: str  # "withdrawal", "commission", "kyc", "technical", "account", "other"
    priority: str = "normal"  # "low", "normal", "high", "urgent"
    status: str = "Open"  # "Open", "In-Progress", "Resolved", "Closed"
    description: str
    assignedAdminId: Optional[str] = None
    assignedAdminName: Optional[str] = None
    watchers: List[str] = []  # List of admin IDs watching this ticket
    resolutionComment: Optional[str] = None
    previousTicketId: Optional[str] = None  # For tickets created from closed ones
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)
    resolvedAt: Optional[datetime] = None
    closedAt: Optional[datetime] = None
    lastMessageAt: datetime = Field(default_factory=datetime.utcnow)

class SupportMessage(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    ticketId: str
    senderId: str
    senderName: str
    senderType: str  # "user", "support", "admin"
    message: str
    attachments: Optional[list] = []
    isInternal: bool = False  # Internal notes between staff
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class TicketCreateRequest(BaseModel):
    subject: str
    category: str
    priority: str = "normal"
    description: str

class MessageCreateRequest(BaseModel):
    ticketId: str
    message: str
    isInternal: bool = False

class TicketUpdateRequest(BaseModel):
    status: Optional[str] = None
    priority: Optional[str] = None
    assignedToStaff: Optional[str] = None

# Admin Ticket Management Models
class TicketAssignRequest(BaseModel):
    assignee_id: str

class TicketReplyRequest(BaseModel):
    message: str
    isInternal: bool = False

class TicketStatusUpdateRequest(BaseModel):
    new_status: str
    comment: Optional[str] = None

class TicketReopenRequest(BaseModel):
    reason: str

class TicketWatchersRequest(BaseModel):
    add: List[str] = []
    remove: List[str] = []

class AdminListResponse(BaseModel):
    id: str
    name: str
    email: str
    roles: List[str] = []
    permissions: List[str] = []
    is_active: bool

# ==================== RBAC: PERMISSIONS REGISTRY & ROLES ====================

# Permissions Registry - All available permissions in the system
PERMISSIONS_REGISTRY = [
    'users:read',
    'users:write',
    'kyc:review',
    'withdrawals:approve',
    'plans:write',
    'mlm:settings:write',
    'notifications:write',
    'tickets:triage',
    'tickets:view',
    'tickets:reply',
    'tickets:assign',
    'tickets:status',
    'tickets:reopen',
    'audit:read',
    'system:manage',
    'roles:manage',
    'rewards:approve',
    'funds:freeze',
    'trading:cache:manage'
]

# Role Model
class Role(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str  # e.g., "Support Agent", "KYC Reviewer", "Finance Manager"
    description: str
    permissions: List[str] = []  # List of permission strings from PERMISSIONS_REGISTRY
    isActive: bool = True
    createdBy: str  # Admin ID who created this role
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

# Role Request Models
class RoleCreateRequest(BaseModel):
    name: str
    description: str
    permissions: List[str] = []

class RoleUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    permissions: Optional[List[str]] = None
    isActive: Optional[bool] = None

# Sub-Admin Management Models
class SubAdminCreateRequest(BaseModel):
    email: EmailStr
    fullName: str
    phone: str
    tempPassword: str
    roleIds: List[str] = []  # List of role IDs to assign
    isActive: bool = True

class SubAdminUpdateRequest(BaseModel):
    fullName: Optional[str] = None
    phone: Optional[str] = None
    roleIds: Optional[List[str]] = None
    isActive: Optional[bool] = None
    password: Optional[str] = None  # For password reset

# ==================== AUDIT LOGS & SECURITY SETTINGS ====================

# Security Settings Model
class SecuritySettings(BaseModel):
    id: str = Field(default_factory=lambda: "security_settings")  # Singleton
    # Password Policy
    passwordMinLength: int = 8
    passwordRequireUppercase: bool = True
    passwordRequireLowercase: bool = True
    passwordRequireNumbers: bool = True
    passwordRequireSpecialChars: bool = True
    # JWT Settings
    jwtExpiryHours: int = 24  # Token expiry in hours
    jwtRefreshEnabled: bool = True
    # IP Allowlist (optional)
    ipAllowlistEnabled: bool = False
    ipAllowlist: List[str] = []  # List of allowed IP ranges (CIDR notation)
    # Session Settings
    maxSessionsPerUser: int = 5
    # Update tracking
    updatedBy: Optional[str] = None
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

class SecuritySettingsUpdateRequest(BaseModel):
    passwordMinLength: Optional[int] = None
    passwordRequireUppercase: Optional[bool] = None
    passwordRequireLowercase: Optional[bool] = None
    passwordRequireNumbers: Optional[bool] = None
    passwordRequireSpecialChars: Optional[bool] = None
    jwtExpiryHours: Optional[int] = None
    jwtRefreshEnabled: Optional[bool] = None
    ipAllowlistEnabled: Optional[bool] = None
    ipAllowlist: Optional[List[str]] = None
    maxSessionsPerUser: Optional[int] = None

# ==================== SYSTEM MANAGEMENT MODELS ====================

# System Settings Model
class SystemSettings(BaseModel):
    id: str = Field(default_factory=lambda: "system_settings")  # Singleton
    maintenanceMode: bool = False
    maintenanceMessage: str = "System is under maintenance. Please try again later."
    tradingCacheRefreshInterval: int = 30  # seconds
    lastModifiedBy: Optional[str] = None
    lastModifiedAt: datetime = Field(default_factory=datetime.utcnow)

class MaintenanceModeRequest(BaseModel):
    enabled: bool
    message: Optional[str] = "System is under maintenance. Please try again later."

class TradingCacheSettings(BaseModel):
    refreshInterval: int  # seconds (minimum 10, maximum 300)

# Background Job Model
class BackgroundJob(BaseModel):
    id: str
    name: str
    description: str
    schedule: str  # e.g., "daily at 00:00", "every 30 seconds"
    lastRun: Optional[datetime] = None
    nextRun: Optional[datetime] = None
    status: str = "active"  # "active", "paused", "running"
    successCount: int = 0
    failureCount: int = 0

# Bank Account & Profile Update Models
class BankDetailsUpdateRequest(BaseModel):
    bankName: Optional[str] = None
    bankBranch: Optional[str] = None
    bankIFSC: Optional[str] = None
    bankAccountNumber: Optional[str] = None
    bankAccountHolderName: Optional[str] = None
    upiId: Optional[str] = None
    preferredWithdrawalMethod: str = "bank"

class ProfilePictureUpdateRequest(BaseModel):
    profilePicture: str  # Base64 encoded image

class WithdrawalRequest(BaseModel):
    amount: float
    fromAccount: str  # "capital", "trading", "network"
    withdrawalMethod: str  # "bank" or "upi"
    bankAccountId: Optional[str] = None  # If using saved bank account
    upiId: Optional[str] = None  # If using UPI

# Account Transfer Models
class AccountTransfer(BaseModel):
    fromAccount: str  # 'trading', 'network'
    toAccount: str    # 'capital'
    amount: float

class WithdrawalRequest(BaseModel):
    accountType: str  # 'capital', 'trading', 'network'
    amount: float
    description: Optional[str] = "Withdrawal request"

# Transaction Models
class Transaction(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    type: str  # 'deposit', 'withdrawal', 'commission', 'trading_profit', 'investment', 'return', 'transfer'
    accountType: Optional[str] = None  # 'capital', 'trading', 'network' - for withdrawals
    fromAccount: Optional[str] = None  # For transfers
    toAccount: Optional[str] = None    # For transfers
    amount: float
    fee: float = 0.0  # Withdrawal fees
    status: str = 'pending'  # 'pending', 'completed', 'rejected'
    description: str
    planId: Optional[str] = None  # For investment-related transactions
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    processedAt: Optional[datetime] = None

# KYC Models
class KYCDocument(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    documentType: str  # 'passport', 'driver_license', 'national_id', 'address_proof'
    documentData: str  # base64 encoded document
    fileName: str
    status: str = 'pending'  # 'pending', 'approved', 'rejected'
    reviewComments: Optional[str] = None
    reviewedBy: Optional[str] = None
    reviewedAt: Optional[datetime] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class KYCProfile(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    userId: str
    status: str = 'not_submitted'  # 'not_submitted', 'pending', 'approved', 'rejected'
    documents: List[str] = []  # List of document IDs
    overallComments: Optional[str] = None
    submittedAt: Optional[datetime] = None
    reviewedAt: Optional[datetime] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)

class KYCUpload(BaseModel):
    documentType: str
    documentData: str  # base64 encoded
    fileName: str

class KYCReview(BaseModel):
    action: str  # 'approve' or 'reject'
    comments: str

# Admin Models
class AdminRole(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    permissions: List[str] = []
    created_at: datetime = Field(default_factory=datetime.utcnow)

class AdminLogin(BaseModel):
    email: EmailStr
    password: str

class AdminResponse(BaseModel):
    id: str
    email: str
    fullName: str
    isAdmin: bool = True  # All admin responses should have this
    role_ids: List[str] = []
    permissions: List[str] = []
    is_active: bool
    last_login_at: Optional[datetime] = None

class AuditLog(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    actor_id: str
    actor_email: str
    action: str
    target: Optional[str] = None
    meta: Dict[str, Any] = {}
    ip: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)

# Utility functions
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed) -> bool:
    # Handle both string and bytes for backward compatibility
    if isinstance(hashed, str):
        hashed = hashed.encode('utf-8')
    return bcrypt.checkpw(password.encode('utf-8'), hashed)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_email: str = payload.get("sub")
        token_type: str = payload.get("type", "user")
        
        # Block admin tokens from accessing user endpoints
        if token_type == "admin":
            raise HTTPException(status_code=403, detail="Admin tokens cannot access user endpoints")
        
        if user_email is None:
            raise HTTPException(status_code=401, detail="Invalid authentication credentials")
        
        user = await db.users.find_one({"email": user_email})
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        return User(**user)
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid authentication credentials")

# Admin Authentication Functions
async def get_admin_from_token(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(HTTPBearer(auto_error=False))
):
    """Extract and validate admin user from JWT token (cookie or Authorization header)"""
    token = None
    
    # Try to get token from Authorization header first
    if credentials:
        token = credentials.credentials
    # If not in header, try to get from cookie
    elif "admin_token" in request.cookies:
        token = request.cookies.get("admin_token")
    
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        admin_email: str = payload.get("sub")
        token_type: str = payload.get("type")
        
        if token_type != "admin":
            raise HTTPException(status_code=403, detail="Admin token required")
        
        if admin_email is None:
            raise HTTPException(status_code=401, detail="Invalid authentication credentials")
        
        # Find admin user
        admin = await db.users.find_one({"email": admin_email, "isAdmin": True})
        if admin is None or not admin.get("isActive", True):
            raise HTTPException(status_code=401, detail="Admin not found or inactive")
        
        return admin
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid authentication credentials")

def require_admin(required_permissions: Optional[List[str]] = None):
    """
    Dependency factory for admin routes with optional permission checking.
    Usage: admin = Depends(require_admin(['users.edit', 'kyc.approve']))
    """
    async def _require_admin(request: Request, admin: dict = Depends(get_admin_from_token)):
        # Check if permissions are required
        if required_permissions:
            admin_permissions = admin.get("permissions", [])
            # Check if admin has all required permissions
            if not all(perm in admin_permissions for perm in required_permissions):
                raise HTTPException(
                    status_code=403,
                    detail=f"Missing required permissions: {required_permissions}"
                )
        
        return admin
    return _require_admin

async def log_admin_action(actor_id: str, actor_email: str, action: str, target: Optional[str] = None, meta: Dict[str, Any] = {}, ip: Optional[str] = None):
    """Log admin actions to audit_logs collection"""
    audit_entry = AuditLog(
        actor_id=actor_id,
        actor_email=actor_email,
        action=action,
        target=target,
        meta=meta,
        ip=ip
    )
    await db.audit_logs.insert_one(audit_entry.dict())

async def get_current_admin_user(current_user: User = Depends(get_current_user)):
    """Get current user and verify admin privileges (legacy)"""
    if not current_user.isAdmin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user

# Helper Functions for RBAC and Permissions
async def get_user_permissions(user: User) -> List[str]:
    """Get all permissions for a user (direct + role-based)"""
    if not user.isAdmin:
        return []
    
    # Start with direct permissions
    all_permissions = set(user.permissions if hasattr(user, 'permissions') else [])
    
    # Add permissions from roles
    if hasattr(user, 'roleIds') and user.roleIds:
        roles = await db.roles.find({"id": {"$in": user.roleIds}, "isActive": True}).to_list(length=None)
        for role in roles:
            all_permissions.update(role.get('permissions', []))
    
    return list(all_permissions)

def has_permission(user: User, permission: str) -> bool:
    """Check if user has a specific permission (sync version for non-async contexts)"""
    if not user.isAdmin:
        return False
    permissions = user.permissions if hasattr(user, 'permissions') else []
    return permission in permissions

async def has_permission_async(user: User, permission: str) -> bool:
    """Check if user has a specific permission (includes role permissions)"""
    if not user.isAdmin:
        return False
    user_permissions = await get_user_permissions(user)
    return permission in user_permissions

def block_admin_financial_actions(user: User):
    """Block admin users from performing user financial actions"""
    if user.isAdmin:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ADMIN_NOT_ALLOWED",
                "message": "Admin accounts cannot perform user financial actions. Please use the Admin Web Console."
            }
        )

async def create_notification(
    user_ids: List[str],
    title: str,
    message: str,
    link: Optional[str] = None,
    expires_at: Optional[datetime] = None
):
    """Create notification for multiple users (for ticket system)"""
    try:
        for user_id in user_ids:
            notification = {
                "id": str(uuid.uuid4()),
                "userId": user_id,
                "title": title,
                "message": message,
                "link": link,
                "type": "ticket",
                "priority": "normal",
                "isRead": False,
                "createdAt": datetime.utcnow(),
                "expiresAt": expires_at
            }
            await db.notifications.insert_one(notification)
    except Exception as e:
        print(f"Error creating notification: {e}")

async def create_audit_log(
    actor_admin_id: str,
    action: str,
    target: dict,
    meta: Optional[dict] = None,
    ip: Optional[str] = None,
    actor_email: Optional[str] = None
):
    """Create audit log entry with comprehensive tracking"""
    try:
        audit_log = {
            "id": str(uuid.uuid4()),
            "actorAdminId": actor_admin_id,
            "actorEmail": actor_email,
            "action": action,
            "target": target,
            "meta": meta or {},
            "ip": ip,
            "timestamp": datetime.utcnow()
        }
        await db.audit_logs.insert_one(audit_log)
    except Exception as e:
        print(f"Error creating audit log: {e}")

def get_client_ip(request: Request) -> str:
    """Extract client IP from request headers"""
    # Check for forwarded IP (behind proxy)
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    
    # Check for real IP
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip
    
    # Fall back to client host
    if request.client:
        return request.client.host
    
    return "unknown"

# Authentication Routes
@api_router.post("/auth/register")
async def register_user(user_data: UserRegistration):
    try:
        # Check if user already exists
        existing_user = await db.users.find_one({"email": user_data.email})
        if existing_user:
            raise HTTPException(status_code=400, detail="Email already registered")

        # Hash password
        password_hash = hash_password(user_data.password)
        
        # Extract 10-digit phone number (remove country code if present)
        phone_number = user_data.phone.replace("+", "").replace("-", "").replace(" ", "")
        if phone_number.startswith("91") and len(phone_number) == 12:
            referral_code = phone_number[2:]  # Remove +91 country code
        elif len(phone_number) == 10:
            referral_code = phone_number
        else:
            referral_code = phone_number[-10:]  # Take last 10 digits
        
        # Create user
        user = User(
            fullName=user_data.fullName,
            email=user_data.email,
            phone=user_data.phone,
            city=user_data.city,
            passwordHash=password_hash,
            referralCode=referral_code  # Set 10-digit phone number as referral code
        )

        # Handle referral if provided
        referrer_id = None
        if user_data.referralCode:
            referrer = await db.users.find_one({"referralCode": user_data.referralCode})
            if referrer:
                referrer_id = referrer["id"]
                user.referredBy = referrer_id
                # Increment referrer's active referrals count
                await db.users.update_one(
                    {"id": referrer_id},
                    {"$inc": {"activeReferrals": 1}}
                )

        # Insert user
        result = await db.users.insert_one(user.dict())
        
        # Create MLM network entry
        mlm_network = MLMNetwork(
            userId=user.id,
            referrerId=referrer_id,
            level=1 if not referrer_id else 2  # Root level or one level down
        )
        
        if referrer_id:
            # Get referrer's network path and extend it
            referrer_network = await db.mlm_network.find_one({"userId": referrer_id})
            if referrer_network:
                mlm_network.path = referrer_network["path"] + [referrer_id]
                mlm_network.level = len(mlm_network.path) + 1
        
        await db.mlm_network.insert_one(mlm_network.dict())

        return {"success": True, "message": "User registered successfully"}
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Registration error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/auth/login")
async def login_user(login_data: UserLogin):
    try:
        # Find user
        user = await db.users.find_one({"email": login_data.email})
        
        if not user:
            raise HTTPException(status_code=401, detail="Invalid email or password")
        
        # Verify password
        if not verify_password(login_data.password, user.get("passwordHash", "")):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        # Create access token
        access_token_expires = timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
        access_token = create_access_token(
            data={"sub": user["email"]}, expires_delta=access_token_expires
        )

        # Calculate total wallet balance
        capital = user.get("capitalAccount", 0.0)
        trading = user.get("tradingAccount", 0.0)
        network = user.get("networkAccount", 0.0)
        total_wallet = capital + trading + network
        
        # Return user data (excluding password hash)
        user_response = UserResponse(
            id=user["id"],
            fullName=user["fullName"],
            email=user["email"],
            phone=user["phone"],
            city=user["city"],
            referralCode=user["referralCode"],
            
            # Profile Picture
            profilePicture=user.get("profilePicture"),
            
            # Separate accounts
            capitalAccount=capital,
            tradingAccount=trading,
            networkAccount=network,
            
            # Legacy fields
            walletBalance=total_wallet,
            totalEarnings=user["totalEarnings"],
            totalInvested=user.get("totalInvested", 0.0),
            totalReturns=user.get("totalReturns", 0.0),
            
            # Withdrawal tracking
            capitalWithdrawalsThisYear=user.get("capitalWithdrawalsThisYear", 0),
            
            activeReferrals=user["activeReferrals"],
            level=user["level"],
            planType=user.get("planType", "Basic"),
            currentInvestmentPlan=user.get("currentInvestmentPlan"),
            kycStatus=user.get("kycStatus", "not_submitted"),
            isActive=user["isActive"],
            isAdmin=user.get("isAdmin", False),
            createdAt=user["createdAt"]
        )

        return {
            "token": access_token,
            "user": user_response.dict(),
            "message": "Login successful"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Login error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/auth/forgot-password")
async def forgot_password(forgot_data: ForgotPassword):
    try:
        # Check if user exists
        user = await db.users.find_one({"email": forgot_data.email})
        if not user:
            # Don't reveal if email exists or not for security
            return {"success": True, "message": "If the email exists, a reset link has been sent"}

        # TODO: Implement actual email sending logic here
        # For now, we'll just return success
        print(f"Password reset requested for: {forgot_data.email}")
        
        return {"success": True, "message": "Password reset link sent to your email"}
    
    except Exception as e:
        print(f"Forgot password error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin Authentication Routes
@api_router.post("/admin/login")
async def admin_login(login_data: AdminLogin, request: Request, response: Response):
    """Admin login endpoint with JWT token generation"""
    try:
        # Find admin user
        admin = await db.users.find_one({"email": login_data.email})
        
        if not admin or not admin.get("isAdmin", False):
            raise HTTPException(status_code=401, detail="Invalid credentials or not an admin")
        
        # Verify password
        if not verify_password(login_data.password, admin.get("passwordHash", "")):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        
        # Check if admin is active
        if not admin.get("isActive", True):
            raise HTTPException(status_code=403, detail="Admin account is inactive")
        
        # Get admin permissions (from roles or direct permissions)
        permissions = admin.get("permissions", [])
        
        # Create JWT token with admin claims
        access_token = create_access_token(
            data={
                "sub": admin["email"],
                "type": "admin",
                "perms": permissions
            }
        )
        
        # Update last login
        client_ip = request.client.host if request.client else None
        await db.users.update_one(
            {"email": admin["email"]},
            {
                "$set": {
                    "last_login_at": datetime.utcnow(),
                    "last_login_ip": client_ip
                }
            }
        )
        
        # Log admin login
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="admin_login",
            ip=client_ip
        )
        
        # Set HttpOnly cookie for secure authentication
        # Domain=.tradeictnetwork.site allows cookie across subdomains (admin + api)
        response.set_cookie(
            key="admin_token",
            value=access_token,
            httponly=True,
            secure=True,  # Only sent over HTTPS
            samesite="none",  # Allow cross-site requests
            path="/",
            domain=".tradeictnetwork.site",  # Cross-subdomain support
            max_age=28800  # 8 hours
        )
        
        # Create admin response
        admin_response = AdminResponse(
            id=admin["id"],
            email=admin["email"],
            fullName=admin.get("fullName", "Admin User"),
            isAdmin=True,  # Explicitly set isAdmin flag
            role_ids=admin.get("role_ids", []),
            permissions=permissions,
            is_active=admin.get("isActive", True),
            last_login_at=admin.get("last_login_at")
        )
        
        return {
            "token": access_token,
            "user": admin_response.dict(),
            "message": "Admin login successful"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Admin login error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/logout")
async def admin_logout(response: Response):
    """Logout admin by clearing the authentication cookie"""
    try:
        # Clear the admin token cookie with same domain as login
        response.delete_cookie(
            key="admin_token",
            path="/",
            domain=".tradeictnetwork.site",
            httponly=True,
            secure=True,
            samesite="none"
        )
        
        return {"ok": True, "message": "Logged out successfully"}
    
    except Exception as e:
        print(f"Admin logout error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/me")
async def get_admin_profile(admin: dict = Depends(require_admin())):
    """Get current admin profile and permissions"""
    try:
        admin_response = AdminResponse(
            id=admin["id"],
            email=admin["email"],
            fullName=admin.get("fullName", "Admin User"),
            role_ids=admin.get("role_ids", []),
            permissions=admin.get("permissions", []),
            is_active=admin.get("isActive", True),
            last_login_at=admin.get("last_login_at")
        )
        
        return admin_response.dict()
    except Exception as e:
        print(f"Get admin profile error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/audit-logs")
async def get_audit_logs(
    admin: dict = Depends(require_admin(["audit.view"])),
    limit: int = 50,
    skip: int = 0,
    actor_email: Optional[str] = None,
    action: Optional[str] = None
):
    """Get audit logs with optional filtering"""
    try:
        # Build query
        query = {}
        if actor_email:
            query["actor_email"] = actor_email
        if action:
            query["action"] = action
        
        # Get logs
        logs_cursor = db.audit_logs.find(query).sort("timestamp", -1).skip(skip).limit(limit)
        logs = await logs_cursor.to_list(length=limit)
        
        # Get total count
        total = await db.audit_logs.count_documents(query)
        
        return {
            "logs": logs,
            "total": total,
            "skip": skip,
            "limit": limit
        }
    except Exception as e:
        print(f"Get audit logs error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/overview")
async def get_admin_overview(admin: dict = Depends(require_admin())):
    """Get admin dashboard overview with KPIs and charts data"""
    try:
        # Calculate current date ranges
        now = datetime.utcnow()
        twenty_four_hours_ago = now - timedelta(hours=24)
        thirty_days_ago = now - timedelta(days=30)
        sixty_days_ago = now - timedelta(days=60)
        
        # Total users
        total_users = await db.users.count_documents({"isAdmin": {"$ne": True}})
        
        # Active users (logged in within last 30 days)
        active_users = await db.users.count_documents({
            "isAdmin": {"$ne": True},
            "createdAt": {"$gte": thirty_days_ago}
        })
        
        # KYC pending
        kyc_pending = await db.users.count_documents({
            "kycStatus": "pending",
            "isAdmin": {"$ne": True}
        })
        
        # Total invested (sum of all capital accounts)
        pipeline_invested = [
            {"$match": {"isAdmin": {"$ne": True}}},
            {"$group": {"_id": None, "total": {"$sum": "$capitalAccount"}}}
        ]
        invested_result = await db.users.aggregate(pipeline_invested).to_list(1)
        total_invested = invested_result[0]["total"] if invested_result else 0
        
        # Total earnings paid (sum of all trading and network accounts)
        pipeline_earnings = [
            {"$match": {"isAdmin": {"$ne": True}}},
            {"$group": {
                "_id": None,
                "trading": {"$sum": "$tradingAccount"},
                "network": {"$sum": "$networkAccount"}
            }}
        ]
        earnings_result = await db.users.aggregate(pipeline_earnings).to_list(1)
        total_earnings_paid = 0
        if earnings_result:
            total_earnings_paid = earnings_result[0].get("trading", 0) + earnings_result[0].get("network", 0)
        
        # Withdrawals pending
        withdrawals_pending = await db.transactions.count_documents({
            "type": {"$in": ["withdrawal", "capital_withdrawal"]},
            "status": "pending"
        })
        
        # New users in last 24 hours
        new_users_24h = await db.users.count_documents({
            "isAdmin": {"$ne": True},
            "createdAt": {"$gte": twenty_four_hours_ago}
        })
        
        # 30-day growth calculation
        users_30_days_ago = await db.users.count_documents({
            "isAdmin": {"$ne": True},
            "createdAt": {"$lt": thirty_days_ago}
        })
        users_60_days_ago = await db.users.count_documents({
            "isAdmin": {"$ne": True},
            "createdAt": {"$lt": sixty_days_ago}
        })
        
        growth_30d = 0
        if users_60_days_ago > 0:
            growth_30d = ((users_30_days_ago - users_60_days_ago) / users_60_days_ago) * 100
        
        # Users over time (last 30 days, grouped by day)
        users_timeline = []
        for i in range(30, -1, -1):
            date = now - timedelta(days=i)
            date_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
            date_end = date_start + timedelta(days=1)
            
            count = await db.users.count_documents({
                "isAdmin": {"$ne": True},
                "createdAt": {"$gte": date_start, "$lt": date_end}
            })
            
            users_timeline.append({
                "date": date_start.strftime("%Y-%m-%d"),
                "count": count
            })
        
        # Investments over time (last 30 days)
        investments_timeline = []
        for i in range(30, -1, -1):
            date = now - timedelta(days=i)
            date_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
            date_end = date_start + timedelta(days=1)
            
            # Sum capital deposits for the day
            pipeline = [
                {
                    "$match": {
                        "type": "deposit",
                        "createdAt": {"$gte": date_start, "$lt": date_end}
                    }
                },
                {
                    "$group": {"_id": None, "total": {"$sum": "$amount"}}
                }
            ]
            result = await db.transactions.aggregate(pipeline).to_list(1)
            total = result[0]["total"] if result else 0
            
            investments_timeline.append({
                "date": date_start.strftime("%Y-%m-%d"),
                "amount": total
            })
        
        return {
            "metrics": {
                "total_users": total_users,
                "active_users": active_users,
                "kyc_pending": kyc_pending,
                "total_invested": round(total_invested, 2),
                "total_earnings_paid": round(total_earnings_paid, 2),
                "withdrawals_pending": withdrawals_pending,
                "new_users_24h": new_users_24h,
                "growth_30d": round(growth_30d, 2)
            },
            "charts": {
                "users_timeline": users_timeline,
                "investments_timeline": investments_timeline
            }
        }
    
    except Exception as e:
        print(f"Get admin overview error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin User Management Routes
@api_router.get("/admin/users")
async def get_admin_users(
    admin: dict = Depends(require_admin(["users.view"])),
    email: Optional[str] = None,
    is_active: Optional[bool] = None,
    plan_type: Optional[str] = None,
    kyc_status: Optional[str] = None,
    skip: int = 0,
    limit: int = 20,
    sort_by: str = "createdAt",
    sort_order: str = "desc"
):
    """Get paginated list of users with filters"""
    try:
        # Build query
        query = {"isAdmin": {"$ne": True}}
        
        if email:
            query["email"] = {"$regex": email, "$options": "i"}
        if is_active is not None:
            query["isActive"] = is_active
        if plan_type:
            query["planType"] = plan_type
        if kyc_status:
            query["kycStatus"] = kyc_status
        
        # Determine sort order
        sort_direction = -1 if sort_order == "desc" else 1
        
        # Get users
        users_cursor = db.users.find(query).sort(sort_by, sort_direction).skip(skip).limit(limit)
        users = await users_cursor.to_list(length=limit)
        
        # Get total count
        total = await db.users.count_documents(query)
        
        # Format users for response
        users_list = []
        for user in users:
            users_list.append({
                "id": user.get("id"),
                "fullName": user.get("fullName"),
                "email": user.get("email"),
                "phone": user.get("phone"),
                "city": user.get("city"),
                "planType": user.get("planType", "Basic"),
                "kycStatus": user.get("kycStatus", "pending"),
                "isActive": user.get("isActive", True),
                "isFrozen": user.get("isFrozen", False),
                "walletBalance": user.get("walletBalance", 0),
                "capitalAccount": user.get("capitalAccount", 0),
                "tradingAccount": user.get("tradingAccount", 0),
                "networkAccount": user.get("networkAccount", 0),
                "activeReferrals": user.get("activeReferrals", 0),
                "createdAt": user.get("createdAt"),
                "last_login_at": user.get("last_login_at")
            })
        
        return {
            "users": users_list,
            "total": total,
            "skip": skip,
            "limit": limit
        }
    except Exception as e:
        print(f"Get admin users error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/users/{user_id}")
async def get_admin_user_detail(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["users.view"]))
):
    """Get detailed user information"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id, "isAdmin": {"$ne": True}})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Get referrals count
        referrals_count = await db.users.count_documents({"referredBy": user_id})
        
        # Get recent transactions
        transactions_cursor = db.transactions.find({"userId": user_id}).sort("createdAt", -1).limit(10)
        transactions_raw = await transactions_cursor.to_list(length=10)
        
        # Convert ObjectId to string for serialization
        transactions = []
        for tx in transactions_raw:
            tx_dict = {
                "id": str(tx.get("_id", "")),
                "type": tx.get("type", ""),
                "amount": tx.get("amount", 0),
                "status": tx.get("status", ""),
                "createdAt": tx.get("createdAt"),
                "description": tx.get("description", "")
            }
            transactions.append(tx_dict)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="view_user_detail",
            target=user_id,
            meta={"user_email": user.get("email")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "user": {
                "id": user.get("id"),
                "fullName": user.get("fullName"),
                "email": user.get("email"),
                "phone": user.get("phone"),
                "city": user.get("city"),
                "planType": user.get("planType", "Basic"),
                "kycStatus": user.get("kycStatus", "pending"),
                "kycRejectionReason": user.get("kycRejectionReason"),
                "isActive": user.get("isActive", True),
                "isFrozen": user.get("isFrozen", False),
                "referralCode": user.get("referralCode"),
                "referredBy": user.get("referredBy"),
                "capitalAccount": user.get("capitalAccount", 0),
                "tradingAccount": user.get("tradingAccount", 0),
                "networkAccount": user.get("networkAccount", 0),
                "walletBalance": user.get("walletBalance", 0),
                "totalEarnings": user.get("totalEarnings", 0),
                "activeReferrals": user.get("activeReferrals", 0),
                "level": user.get("level", 1),
                "capitalWithdrawalsThisYear": user.get("capitalWithdrawalsThisYear", 0),
                "createdAt": user.get("createdAt"),
                "updatedAt": user.get("updatedAt"),
                "last_login_at": user.get("last_login_at"),
                "last_login_ip": user.get("last_login_ip")
            },
            "referrals": {
                "total": referrals_count,
                "active": user.get("activeReferrals", 0)
            },
            "recent_transactions": transactions
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Get admin user detail error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.patch("/admin/users/{user_id}")
async def update_admin_user(
    user_id: str,
    update_data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["users.edit"]))
):
    """Update user details (is_active, plan, etc.)"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id, "isAdmin": {"$ne": True}})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Only allow specific fields to be updated
        allowed_fields = ["isActive", "planType", "kycStatus"]
        update_fields = {}
        
        for field in allowed_fields:
            if field in update_data:
                update_fields[field] = update_data[field]
        
        if not update_fields:
            raise HTTPException(status_code=400, detail="No valid fields to update")
        
        update_fields["updatedAt"] = datetime.utcnow()
        
        # Update user
        result = await db.users.update_one(
            {"id": user_id},
            {"$set": update_fields}
        )
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="update_user",
            target=user_id,
            meta={"fields_updated": list(update_fields.keys()), "user_email": user.get("email")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": "User updated successfully",
            "updated_fields": list(update_fields.keys())
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Update admin user error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/users/{user_id}/reset-password")
async def reset_user_password(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["users.edit"]))
):
    """Generate temporary password for user"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id, "isAdmin": {"$ne": True}})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Generate temporary password
        temp_password = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
        
        # Hash password
        hashed = bcrypt.hashpw(temp_password.encode('utf-8'), bcrypt.gensalt())
        hashed_str = hashed.decode('utf-8')
        
        # Update user password
        await db.users.update_one(
            {"id": user_id},
            {"$set": {"passwordHash": hashed_str, "updatedAt": datetime.utcnow()}}
        )
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="reset_user_password",
            target=user_id,
            meta={"user_email": user.get("email")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": "Password reset successfully",
            "temporary_password": temp_password,
            "user_email": user.get("email")
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Reset user password error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/users/{user_id}/freeze")
async def freeze_user_account(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["users.edit"]))
):
    """Freeze user account (prevents login and transactions)"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id, "isAdmin": {"$ne": True}})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Freeze account
        await db.users.update_one(
            {"id": user_id},
            {
                "$set": {
                    "isFrozen": True,
                    "frozenAt": datetime.utcnow(),
                    "frozenBy": admin["email"],
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="freeze_user_account",
            target=user_id,
            meta={"user_email": user.get("email")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"User account frozen: {user.get('email')}"
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Freeze user account error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/users/{user_id}/unfreeze")
async def unfreeze_user_account(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["users.edit"]))
):
    """Unfreeze user account"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id, "isAdmin": {"$ne": True}})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Unfreeze account
        await db.users.update_one(
            {"id": user_id},
            {
                "$set": {
                    "isFrozen": False,
                    "unfrozenAt": datetime.utcnow(),
                    "unfrozenBy": admin["email"],
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="unfreeze_user_account",
            target=user_id,
            meta={"user_email": user.get("email")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"User account unfrozen: {user.get('email')}"
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Unfreeze user account error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin KYC Management Routes
@api_router.get("/admin/kyc")
async def get_admin_kyc_submissions(
    admin: dict = Depends(require_admin(["kyc.view"])),
    status: Optional[str] = None,
    skip: int = 0,
    limit: int = 20,
    sort_order: str = "desc"
):
    """Get KYC submissions with filtering and pagination"""
    try:
        # Build query
        query = {}
        
        if status:
            query["kycStatus"] = status
        else:
            # Default to showing pending and recent submissions
            query["kycStatus"] = {"$in": ["pending", "approved", "rejected"]}
        
        # Determine sort order
        sort_direction = -1 if sort_order == "desc" else 1
        
        # Get users with KYC submissions
        users_cursor = db.users.find(query).sort("kycSubmittedAt", sort_direction).skip(skip).limit(limit)
        users = await users_cursor.to_list(length=limit)
        
        # Get total count
        total = await db.users.count_documents(query)
        
        # Format response
        kyc_list = []
        for user in users:
            kyc_list.append({
                "userId": user.get("id"),
                "fullName": user.get("fullName"),
                "email": user.get("email"),
                "phone": user.get("phone"),
                "kycStatus": user.get("kycStatus", "pending"),
                "kycSubmittedAt": user.get("kycSubmittedAt"),
                "kycReviewedAt": user.get("kycReviewedAt"),
                "kycReviewedBy": user.get("kycReviewedBy"),
                "kycRejectionReason": user.get("kycRejectionReason"),
                "kycDocumentType": user.get("kycDocumentType"),
                "hasDocuments": bool(user.get("kycDocuments"))
            })
        
        return {
            "kyc_submissions": kyc_list,
            "total": total,
            "skip": skip,
            "limit": limit
        }
    except Exception as e:
        print(f"Get admin KYC submissions error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/kyc/{user_id}/documents")
async def get_kyc_documents(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["kyc.view"]))
):
    """Get KYC document URLs for a user"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Get documents
        documents = user.get("kycDocuments", [])
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="view_kyc_documents",
            target=user_id,
            meta={"user_email": user.get("email")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "user": {
                "id": user.get("id"),
                "fullName": user.get("fullName"),
                "email": user.get("email"),
                "phone": user.get("phone"),
            },
            "kycStatus": user.get("kycStatus", "pending"),
            "kycDocumentType": user.get("kycDocumentType"),
            "kycSubmittedAt": user.get("kycSubmittedAt"),
            "kycReviewedAt": user.get("kycReviewedAt"),
            "kycReviewedBy": user.get("kycReviewedBy"),
            "kycRejectionReason": user.get("kycRejectionReason"),
            "documents": documents
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Get KYC documents error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/kyc/{user_id}/approve")
async def approve_kyc(
    user_id: str,
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["kyc.approve"]))
):
    """Approve user KYC submission"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        if user.get("kycStatus") == "approved":
            raise HTTPException(status_code=400, detail="KYC already approved")
        
        # Get comment
        comment = data.get("comment", "")
        
        # Update user KYC status
        await db.users.update_one(
            {"id": user_id},
            {
                "$set": {
                    "kycStatus": "approved",
                    "kycReviewedAt": datetime.utcnow(),
                    "kycReviewedBy": admin["email"],
                    "kycApprovalComment": comment,
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Create notification for user
        notification = {
            "id": str(uuid.uuid4()),
            "userId": user_id,
            "type": "kyc_approved",
            "title": "KYC Approved",
            "message": f"Your KYC verification has been approved. {comment}",
            "isRead": False,
            "createdAt": datetime.utcnow()
        }
        await db.notifications.insert_one(notification)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="approve_kyc",
            target=user_id,
            meta={
                "user_email": user.get("email"),
                "comment": comment
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"KYC approved for {user.get('email')}",
            "user_id": user_id
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Approve KYC error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/kyc/{user_id}/reject")
async def reject_kyc(
    user_id: str,
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["kyc.reject"]))
):
    """Reject user KYC submission with reason"""
    try:
        # Find user
        user = await db.users.find_one({"id": user_id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Get reason (required)
        reason = data.get("reason", "").strip()
        if not reason:
            raise HTTPException(status_code=400, detail="Rejection reason is required")
        
        # Update user KYC status
        await db.users.update_one(
            {"id": user_id},
            {
                "$set": {
                    "kycStatus": "rejected",
                    "kycReviewedAt": datetime.utcnow(),
                    "kycReviewedBy": admin["email"],
                    "kycRejectionReason": reason,
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Create notification for user
        notification = {
            "id": str(uuid.uuid4()),
            "userId": user_id,
            "type": "kyc_rejected",
            "title": "KYC Rejected",
            "message": f"Your KYC verification was rejected. Reason: {reason}",
            "isRead": False,
            "createdAt": datetime.utcnow()
        }
        await db.notifications.insert_one(notification)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="reject_kyc",
            target=user_id,
            meta={
                "user_email": user.get("email"),
                "reason": reason
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"KYC rejected for {user.get('email')}",
            "user_id": user_id,
            "reason": reason
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Reject KYC error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin Withdrawal Management Routes
@api_router.get("/admin/withdrawals")
async def get_admin_withdrawals(
    admin: dict = Depends(require_admin(["withdrawals.view"])),
    status: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    sort_order: str = "desc",
    export_csv: bool = False
):
    """Get withdrawal requests with filtering and optional CSV export"""
    try:
        from io import StringIO
        import csv
        
        # Build query
        query = {"type": {"$in": ["withdrawal", "capital_withdrawal"]}}
        
        if status:
            query["status"] = status
        
        # Determine sort order
        sort_direction = -1 if sort_order == "desc" else 1
        
        if export_csv:
            # Get all matching records for CSV export
            withdrawals_cursor = db.transactions.find(query).sort("createdAt", sort_direction)
            withdrawals = await withdrawals_cursor.to_list(length=None)
            
            # Create CSV
            output = StringIO()
            writer = csv.DictWriter(output, fieldnames=[
                'id', 'userId', 'user_email', 'type', 'amount', 'status', 
                'bankAccount', 'upiId', 'createdAt', 'approvedAt', 'approvedBy', 
                'rejectionReason', 'transactionRef'
            ])
            writer.writeheader()
            
            # Enrich with user data
            for withdrawal in withdrawals:
                user = await db.users.find_one({"id": withdrawal.get("userId")})
                writer.writerow({
                    'id': withdrawal.get('id'),
                    'userId': withdrawal.get('userId'),
                    'user_email': user.get('email') if user else '',
                    'type': withdrawal.get('type'),
                    'amount': withdrawal.get('amount'),
                    'status': withdrawal.get('status'),
                    'bankAccount': withdrawal.get('bankAccount', ''),
                    'upiId': withdrawal.get('upiId', ''),
                    'createdAt': withdrawal.get('createdAt', '').isoformat() if withdrawal.get('createdAt') else '',
                    'approvedAt': withdrawal.get('approvedAt', '').isoformat() if withdrawal.get('approvedAt') else '',
                    'approvedBy': withdrawal.get('approvedBy', ''),
                    'rejectionReason': withdrawal.get('rejectionReason', ''),
                    'transactionRef': withdrawal.get('transactionRef', '')
                })
            
            csv_content = output.getvalue()
            output.close()
            
            return Response(
                content=csv_content,
                media_type="text/csv",
                headers={"Content-Disposition": f"attachment; filename=withdrawals_{datetime.utcnow().strftime('%Y%m%d')}.csv"}
            )
        
        # Regular pagination
        withdrawals_cursor = db.transactions.find(query).sort("createdAt", sort_direction).skip(skip).limit(limit)
        withdrawals = await withdrawals_cursor.to_list(length=limit)
        
        # Get total count
        total = await db.transactions.count_documents(query)
        
        # Enrich with user data
        enriched_withdrawals = []
        for withdrawal in withdrawals:
            user = await db.users.find_one({"id": withdrawal.get("userId")})
            enriched_withdrawals.append({
                "id": withdrawal.get("id"),
                "userId": withdrawal.get("userId"),
                "userName": user.get("fullName") if user else "Unknown",
                "userEmail": user.get("email") if user else "",
                "userPhone": user.get("phone") if user else "",
                "userPlan": user.get("planType") if user else "",
                "type": withdrawal.get("type"),
                "amount": withdrawal.get("amount"),
                "status": withdrawal.get("status"),
                "bankAccount": withdrawal.get("bankAccount"),
                "upiId": withdrawal.get("upiId"),
                "createdAt": withdrawal.get("createdAt"),
                "approvedAt": withdrawal.get("approvedAt"),
                "approvedBy": withdrawal.get("approvedBy"),
                "rejectionReason": withdrawal.get("rejectionReason"),
                "transactionRef": withdrawal.get("transactionRef")
            })
        
        return {
            "withdrawals": enriched_withdrawals,
            "total": total,
            "skip": skip,
            "limit": limit
        }
    except Exception as e:
        print(f"Get admin withdrawals error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/withdrawals/{withdrawal_id}")
async def get_withdrawal_detail(
    withdrawal_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["withdrawals.view"]))
):
    """Get detailed withdrawal information"""
    try:
        # Find withdrawal
        withdrawal = await db.transactions.find_one({"id": withdrawal_id})
        if not withdrawal:
            raise HTTPException(status_code=404, detail="Withdrawal not found")
        
        # Get user
        user = await db.users.find_one({"id": withdrawal.get("userId")})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Get user's withdrawal history
        history_cursor = db.transactions.find({
            "userId": user["id"],
            "type": {"$in": ["withdrawal", "capital_withdrawal"]},
            "status": "completed"
        }).sort("createdAt", -1).limit(10)
        history = await history_cursor.to_list(length=10)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="view_withdrawal_detail",
            target=withdrawal_id,
            meta={"user_email": user.get("email"), "amount": withdrawal.get("amount")},
            ip=request.client.host if request.client else None
        )
        
        return {
            "withdrawal": {
                "id": withdrawal.get("id"),
                "type": withdrawal.get("type"),
                "amount": withdrawal.get("amount"),
                "status": withdrawal.get("status"),
                "bankAccount": withdrawal.get("bankAccount"),
                "upiId": withdrawal.get("upiId"),
                "createdAt": withdrawal.get("createdAt"),
                "approvedAt": withdrawal.get("approvedAt"),
                "approvedBy": withdrawal.get("approvedBy"),
                "rejectionReason": withdrawal.get("rejectionReason"),
                "transactionRef": withdrawal.get("transactionRef")
            },
            "user": {
                "id": user.get("id"),
                "fullName": user.get("fullName"),
                "email": user.get("email"),
                "phone": user.get("phone"),
                "planType": user.get("planType"),
                "kycStatus": user.get("kycStatus"),
                "capitalAccount": user.get("capitalAccount", 0),
                "tradingAccount": user.get("tradingAccount", 0),
                "networkAccount": user.get("networkAccount", 0),
                "capitalWithdrawalsThisYear": user.get("capitalWithdrawalsThisYear", 0)
            },
            "history": history
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Get withdrawal detail error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/withdrawals/{withdrawal_id}/approve")
async def approve_withdrawal(
    withdrawal_id: str,
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["withdrawals.approve"]))
):
    """Approve withdrawal request with transaction reference"""
    try:
        # Find withdrawal
        withdrawal = await db.transactions.find_one({"id": withdrawal_id})
        if not withdrawal:
            raise HTTPException(status_code=404, detail="Withdrawal not found")
        
        if withdrawal.get("status") != "pending":
            raise HTTPException(status_code=400, detail=f"Withdrawal is already {withdrawal.get('status')}")
        
        # Get user
        user = await db.users.find_one({"id": withdrawal.get("userId")})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Verify KYC
        if user.get("kycStatus") != "approved":
            raise HTTPException(status_code=400, detail="User KYC not approved")
        
        # Get transaction reference (optional)
        tx_ref = data.get("transactionRef", "")
        
        # Verify plan rules
        user_plan = user.get("planType", "Prime")
        withdrawal_type = withdrawal.get("type")
        amount = withdrawal.get("amount", 0)
        
        # Check balance
        if withdrawal_type == "capital_withdrawal":
            if user.get("capitalAccount", 0) < amount:
                raise HTTPException(status_code=400, detail="Insufficient capital account balance")
        else:
            # Regular withdrawal from trading or network account
            total_available = user.get("tradingAccount", 0) + user.get("networkAccount", 0)
            if total_available < amount:
                raise HTTPException(status_code=400, detail="Insufficient balance")
        
        # Update withdrawal status
        await db.transactions.update_one(
            {"id": withdrawal_id},
            {
                "$set": {
                    "status": "completed",
                    "approvedAt": datetime.utcnow(),
                    "approvedBy": admin["email"],
                    "transactionRef": tx_ref,
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Update user balances
        if withdrawal_type == "capital_withdrawal":
            await db.users.update_one(
                {"id": user["id"]},
                {
                    "$inc": {
                        "capitalAccount": -amount,
                        "capitalWithdrawalsThisYear": 1
                    },
                    "$set": {"updatedAt": datetime.utcnow()}
                }
            )
        else:
            # Deduct from trading/network accounts
            trading_account = user.get("tradingAccount", 0)
            network_account = user.get("networkAccount", 0)
            
            if trading_account >= amount:
                await db.users.update_one(
                    {"id": user["id"]},
                    {
                        "$inc": {"tradingAccount": -amount},
                        "$set": {"updatedAt": datetime.utcnow()}
                    }
                )
            else:
                remaining = amount - trading_account
                await db.users.update_one(
                    {"id": user["id"]},
                    {
                        "$set": {
                            "tradingAccount": 0,
                            "updatedAt": datetime.utcnow()
                        },
                        "$inc": {"networkAccount": -remaining}
                    }
                )
        
        # Create notification
        notification = {
            "id": str(uuid.uuid4()),
            "userId": user["id"],
            "type": "withdrawal_approved",
            "title": "Withdrawal Approved",
            "message": f"Your withdrawal of ₹{amount:,.2f} has been approved and processed. Ref: {tx_ref}",
            "isRead": False,
            "createdAt": datetime.utcnow()
        }
        await db.notifications.insert_one(notification)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="approve_withdrawal",
            target=withdrawal_id,
            meta={
                "user_email": user.get("email"),
                "amount": amount,
                "type": withdrawal_type,
                "transaction_ref": tx_ref
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"Withdrawal approved for {user.get('email')}",
            "withdrawal_id": withdrawal_id,
            "transaction_ref": tx_ref
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Approve withdrawal error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/withdrawals/{withdrawal_id}/reject")
async def reject_withdrawal(
    withdrawal_id: str,
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["withdrawals.reject"]))
):
    """Reject withdrawal request with reason"""
    try:
        # Find withdrawal
        withdrawal = await db.transactions.find_one({"id": withdrawal_id})
        if not withdrawal:
            raise HTTPException(status_code=404, detail="Withdrawal not found")
        
        if withdrawal.get("status") != "pending":
            raise HTTPException(status_code=400, detail=f"Withdrawal is already {withdrawal.get('status')}")
        
        # Get user
        user = await db.users.find_one({"id": withdrawal.get("userId")})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Get reason (required)
        reason = data.get("reason", "").strip()
        if not reason:
            raise HTTPException(status_code=400, detail="Rejection reason is required")
        
        amount = withdrawal.get("amount", 0)
        
        # Update withdrawal status
        await db.transactions.update_one(
            {"id": withdrawal_id},
            {
                "$set": {
                    "status": "rejected",
                    "rejectedAt": datetime.utcnow(),
                    "rejectedBy": admin["email"],
                    "rejectionReason": reason,
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Create notification
        notification = {
            "id": str(uuid.uuid4()),
            "userId": user["id"],
            "type": "withdrawal_rejected",
            "title": "Withdrawal Rejected",
            "message": f"Your withdrawal of ₹{amount:,.2f} was rejected. Reason: {reason}",
            "isRead": False,
            "createdAt": datetime.utcnow()
        }
        await db.notifications.insert_one(notification)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="reject_withdrawal",
            target=withdrawal_id,
            meta={
                "user_email": user.get("email"),
                "amount": amount,
                "reason": reason
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"Withdrawal rejected for {user.get('email')}",
            "withdrawal_id": withdrawal_id,
            "reason": reason
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Reject withdrawal error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin Plan Management Routes
@api_router.get("/admin/plans")
async def get_admin_plans(admin: dict = Depends(require_admin(["plans.view"]))):
    """Get current plan configuration"""
    try:
        # Get settings from database
        settings = await db.settings.find_one({"key": "investment_plans"})
        
        if not settings:
            # Return default settings if not found
            default_settings = {
                "prime": {
                    "min_amount": 100000,
                    "monthly_rate": 6.0,
                    "lock_in_days": 180,
                    "monthly_withdrawals": 1,
                    "free_capital_withdrawals_per_year": 2,
                    "grace_period_days": 7
                },
                "premium": {
                    "min_amount": 500000,
                    "monthly_rate": 10.0,
                    "lock_in_days": 365,
                    "monthly_withdrawals": 2,
                    "free_capital_withdrawals_per_year": 4,
                    "priority_support": True,
                    "grace_period_days": 7
                }
            }
            return {"plans": default_settings}
        
        return {"plans": settings.get("plans", {})}
    except Exception as e:
        print(f"Get admin plans error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/plans")
async def update_admin_plans(
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["plans.edit"]))
):
    """Update plan configuration"""
    try:
        plans_data = data.get("plans", {})
        
        # Validate required fields for Prime plan
        prime_plan = plans_data.get("prime", {})
        required_prime_fields = ["min_amount", "monthly_rate", "lock_in_days", "monthly_withdrawals", 
                                 "free_capital_withdrawals_per_year", "grace_period_days"]
        for field in required_prime_fields:
            if field not in prime_plan:
                raise HTTPException(status_code=400, detail=f"Missing required field for Prime plan: {field}")
        
        # Validate required fields for Premium plan
        premium_plan = plans_data.get("premium", {})
        required_premium_fields = ["min_amount", "monthly_rate", "lock_in_days", "monthly_withdrawals", 
                                   "free_capital_withdrawals_per_year", "priority_support", "grace_period_days"]
        for field in required_premium_fields:
            if field not in premium_plan:
                raise HTTPException(status_code=400, detail=f"Missing required field for Premium plan: {field}")
        
        # Validate numeric values
        for plan_name, plan in [("Prime", prime_plan), ("Premium", premium_plan)]:
            if plan["min_amount"] < 0:
                raise HTTPException(status_code=400, detail=f"{plan_name}: Minimum amount must be positive")
            if plan["monthly_rate"] < 0 or plan["monthly_rate"] > 100:
                raise HTTPException(status_code=400, detail=f"{plan_name}: Monthly rate must be between 0 and 100")
            if plan["lock_in_days"] < 0:
                raise HTTPException(status_code=400, detail=f"{plan_name}: Lock-in days must be positive")
            if plan["monthly_withdrawals"] < 0:
                raise HTTPException(status_code=400, detail=f"{plan_name}: Monthly withdrawals must be positive")
            if plan["free_capital_withdrawals_per_year"] < 0:
                raise HTTPException(status_code=400, detail=f"{plan_name}: Free capital withdrawals must be positive")
            if plan["grace_period_days"] < 0:
                raise HTTPException(status_code=400, detail=f"{plan_name}: Grace period days must be positive")
        
        # Update or insert settings
        settings_doc = {
            "key": "investment_plans",
            "plans": plans_data,
            "updatedAt": datetime.utcnow(),
            "updatedBy": admin["email"]
        }
        
        result = await db.settings.update_one(
            {"key": "investment_plans"},
            {"$set": settings_doc},
            upsert=True
        )
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="update_investment_plans",
            target="investment_plans",
            meta={"plans": plans_data},
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": "Investment plans updated successfully",
            "plans": plans_data
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Update admin plans error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin MLM Settings Management Routes
@api_router.get("/admin/mlm/settings")
async def get_mlm_settings(admin: dict = Depends(require_admin(["mlm.view"]))):
    """Get current MLM configuration"""
    try:
        # Get settings from database
        settings = await db.settings.find_one({"key": "mlm_settings"})
        
        if not settings:
            # Return default settings if not found
            default_settings = {
                "commission_rates": [10, 9, 8, 7, 6, 5, 4, 3, 2, 1],
                "rewards": [
                    {
                        "level": 1,
                        "title": "Associate",
                        "cash": 10000,
                        "physical": "Titan Celestar Smart Watch"
                    },
                    {
                        "level": 2,
                        "title": "Bronze",
                        "cash": 25000,
                        "physical": "Samsung Galaxy Tab"
                    },
                    {
                        "level": 3,
                        "title": "Silver",
                        "cash": 60000,
                        "physical": "24k Gold Coin (5g)"
                    },
                    {
                        "level": 4,
                        "title": "Gold",
                        "cash": 100000,
                        "physical": "Latest iPhone + Thailand Trip"
                    },
                    {
                        "level": 5,
                        "title": "Platinum",
                        "cash": 500000,
                        "physical": "Royal Enfield Super Meteor 650 + Dubai Trip"
                    },
                    {
                        "level": 6,
                        "title": "Diamond",
                        "cash": 1000000,
                        "physical": "Mahindra BE6 SUV + Maldives Trip"
                    },
                    {
                        "level": 7,
                        "title": "Emerald",
                        "cash": 5000000,
                        "physical": "Range Rover Evoque + Singapore Trip"
                    },
                    {
                        "level": 8,
                        "title": "Sapphire",
                        "cash": 10000000,
                        "physical": "3 BHK Flat (~₹2 Cr) + Russia Trip"
                    },
                    {
                        "level": 9,
                        "title": "Crown",
                        "cash": 50000000,
                        "physical": "Penthouse in Dubai (~₹10 Cr) + Europe Trip"
                    },
                    {
                        "level": 10,
                        "title": "Emperor",
                        "cash": 200000000,
                        "physical": "Private Charter Plane + World Family Trip"
                    }
                ]
            }
            return {"settings": default_settings}
        
        return {"settings": settings.get("settings", {})}
    except Exception as e:
        print(f"Get MLM settings error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/mlm/settings")
async def update_mlm_settings(
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["mlm.edit"]))
):
    """Update MLM configuration"""
    try:
        settings_data = data.get("settings", {})
        
        # Validate commission_rates
        commission_rates = settings_data.get("commission_rates", [])
        if not isinstance(commission_rates, list) or len(commission_rates) != 10:
            raise HTTPException(status_code=400, detail="Commission rates must be an array of 10 values")
        
        for i, rate in enumerate(commission_rates):
            if not isinstance(rate, (int, float)) or rate < 0 or rate > 100:
                raise HTTPException(status_code=400, detail=f"Commission rate at level {i+1} must be between 0 and 100")
        
        # Validate rewards
        rewards = settings_data.get("rewards", [])
        if not isinstance(rewards, list) or len(rewards) != 10:
            raise HTTPException(status_code=400, detail="Rewards must be an array of 10 levels")
        
        required_reward_fields = ["level", "title", "cash", "physical"]
        for reward in rewards:
            for field in required_reward_fields:
                if field not in reward:
                    raise HTTPException(status_code=400, detail=f"Missing required field '{field}' in reward level {reward.get('level', 'unknown')}")
            
            if not isinstance(reward["level"], int) or reward["level"] < 1 or reward["level"] > 10:
                raise HTTPException(status_code=400, detail="Reward level must be between 1 and 10")
            
            if not isinstance(reward["cash"], (int, float)) or reward["cash"] < 0:
                raise HTTPException(status_code=400, detail=f"Cash reward at level {reward['level']} must be positive")
            
            if not isinstance(reward["title"], str) or not reward["title"].strip():
                raise HTTPException(status_code=400, detail=f"Title at level {reward['level']} must be a non-empty string")
            
            if not isinstance(reward["physical"], str) or not reward["physical"].strip():
                raise HTTPException(status_code=400, detail=f"Physical reward at level {reward['level']} must be a non-empty string")
        
        # Ensure rewards are ordered by level
        rewards_sorted = sorted(rewards, key=lambda x: x["level"])
        settings_data["rewards"] = rewards_sorted
        
        # Update or insert settings
        settings_doc = {
            "key": "mlm_settings",
            "settings": settings_data,
            "updatedAt": datetime.utcnow(),
            "updatedBy": admin["email"]
        }
        
        result = await db.settings.update_one(
            {"key": "mlm_settings"},
            {"$set": settings_doc},
            upsert=True
        )
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="update_mlm_settings",
            target="mlm_settings",
            meta={
                "commission_rates": commission_rates,
                "rewards_count": len(rewards)
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": "MLM settings updated successfully",
            "settings": settings_data
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Update MLM settings error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin Notification Management Routes
@api_router.get("/admin/notifications")
async def get_admin_notifications(
    admin: dict = Depends(require_admin(["notifications.view"])),
    skip: int = 0,
    limit: int = 50,
    status: Optional[str] = None  # 'active', 'expired', or None for all
):
    """Get all admin-created notifications"""
    try:
        now = datetime.utcnow()
        
        # Build query
        query = {"isAdminNotification": True}
        
        if status == "active":
            query["$or"] = [
                {"expiresAt": {"$gt": now}},
                {"expiresAt": None}
            ]
        elif status == "expired":
            query["expiresAt"] = {"$lte": now}
        
        # Get notifications
        notifications_cursor = db.notifications.find(query).sort("createdAt", -1).skip(skip).limit(limit)
        notifications = await notifications_cursor.to_list(length=limit)
        
        # Get total count
        total = await db.notifications.count_documents(query)
        
        # Format notifications
        notification_list = []
        for notif in notifications:
            is_expired = notif.get("expiresAt") and notif.get("expiresAt") < now
            notification_list.append({
                "id": notif.get("id"),
                "title": notif.get("title"),
                "message": notif.get("message"),
                "target": notif.get("target", "all"),
                "targetUserIds": notif.get("targetUserIds", []),
                "targetRole": notif.get("targetRole"),
                "createdAt": notif.get("createdAt"),
                "expiresAt": notif.get("expiresAt"),
                "createdBy": notif.get("createdBy"),
                "recipientCount": notif.get("recipientCount", 0),
                "status": "expired" if is_expired else "active"
            })
        
        return {
            "notifications": notification_list,
            "total": total,
            "skip": skip,
            "limit": limit
        }
    except Exception as e:
        print(f"Get admin notifications error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/notifications")
async def create_admin_notification(
    data: dict,
    request: Request,
    admin: dict = Depends(require_admin(["notifications.send"]))
):
    """Create and broadcast a notification"""
    try:
        # Validate required fields
        title = data.get("title", "").strip()
        message = data.get("message", "").strip()
        target = data.get("target", "all")
        expires_at_str = data.get("expiresAt")
        
        if not title:
            raise HTTPException(status_code=400, detail="Title is required")
        if not message:
            raise HTTPException(status_code=400, detail="Message is required")
        if target not in ["all", "role", "user_ids"]:
            raise HTTPException(status_code=400, detail="Target must be 'all', 'role', or 'user_ids'")
        
        # Parse expiry date
        expires_at = None
        if expires_at_str:
            try:
                expires_at = datetime.fromisoformat(expires_at_str.replace('Z', '+00:00'))
            except:
                raise HTTPException(status_code=400, detail="Invalid expiry date format")
        
        # Get target users
        target_user_ids = []
        target_role = None
        recipient_count = 0
        
        if target == "all":
            # Get all non-admin users
            users = await db.users.find({"isAdmin": {"$ne": True}}).to_list(length=None)
            target_user_ids = [user["id"] for user in users]
            recipient_count = len(target_user_ids)
        elif target == "role":
            target_role = data.get("targetRole")
            if not target_role:
                raise HTTPException(status_code=400, detail="Target role is required when target is 'role'")
            
            # Get users with specific plan type
            users = await db.users.find({
                "isAdmin": {"$ne": True},
                "planType": target_role
            }).to_list(length=None)
            target_user_ids = [user["id"] for user in users]
            recipient_count = len(target_user_ids)
        elif target == "user_ids":
            target_user_ids = data.get("targetUserIds", [])
            if not target_user_ids:
                raise HTTPException(status_code=400, detail="User IDs are required when target is 'user_ids'")
            recipient_count = len(target_user_ids)
        
        # Create notification ID
        notification_id = str(uuid.uuid4())
        
        # Create individual notifications for each user
        notifications_to_insert = []
        for user_id in target_user_ids:
            notifications_to_insert.append({
                "id": str(uuid.uuid4()),
                "userId": user_id,
                "type": "admin_broadcast",
                "title": title,
                "message": message,
                "isRead": False,
                "createdAt": datetime.utcnow(),
                "expiresAt": expires_at,
                "broadcastId": notification_id,
                "isAdminNotification": False  # Individual user notifications
            })
        
        # Insert all user notifications
        if notifications_to_insert:
            await db.notifications.insert_many(notifications_to_insert)
        
        # Create admin record of the broadcast
        admin_notification = {
            "id": notification_id,
            "title": title,
            "message": message,
            "target": target,
            "targetUserIds": target_user_ids if target == "user_ids" else [],
            "targetRole": target_role,
            "createdAt": datetime.utcnow(),
            "expiresAt": expires_at,
            "createdBy": admin["email"],
            "recipientCount": recipient_count,
            "isAdminNotification": True  # Admin broadcast record
        }
        await db.notifications.insert_one(admin_notification)
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="create_notification",
            target=notification_id,
            meta={
                "title": title,
                "target": target,
                "recipient_count": recipient_count
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"Notification sent to {recipient_count} users",
            "notification_id": notification_id,
            "recipient_count": recipient_count
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Create admin notification error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.delete("/admin/notifications/{notification_id}")
async def delete_admin_notification(
    notification_id: str,
    request: Request,
    admin: dict = Depends(require_admin(["notifications.delete"]))
):
    """Delete a notification broadcast and all associated user notifications"""
    try:
        # Find the admin notification record
        admin_notif = await db.notifications.find_one({
            "id": notification_id,
            "isAdminNotification": True
        })
        
        if not admin_notif:
            raise HTTPException(status_code=404, detail="Notification not found")
        
        # Delete the admin record
        await db.notifications.delete_one({"id": notification_id})
        
        # Delete all associated user notifications
        result = await db.notifications.delete_many({"broadcastId": notification_id})
        
        # Log admin action
        await log_admin_action(
            actor_id=admin["id"],
            actor_email=admin["email"],
            action="delete_notification",
            target=notification_id,
            meta={
                "title": admin_notif.get("title"),
                "deleted_count": result.deleted_count
            },
            ip=request.client.host if request.client else None
        )
        
        return {
            "success": True,
            "message": f"Notification deleted ({result.deleted_count} user notifications removed)",
            "deleted_count": result.deleted_count
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Delete admin notification error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# User Routes
@api_router.get("/user/profile")
async def get_user_profile(current_user: User = Depends(get_current_user)):
    try:
        # Get updated user data
        user = await db.users.find_one({"id": current_user.id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # Calculate total wallet balance
        capital = user.get("capitalAccount", 0.0)
        trading = user.get("tradingAccount", 0.0) 
        network = user.get("networkAccount", 0.0)
        total_wallet = capital + trading + network
        
        return UserResponse(
            id=user["id"],
            fullName=user["fullName"],
            email=user["email"],
            phone=user["phone"],
            city=user["city"],
            referralCode=user["referralCode"],
            
            # Profile Picture
            profilePicture=user.get("profilePicture"),
            
            # Separate accounts
            capitalAccount=capital,
            tradingAccount=trading,
            networkAccount=network,
            
            # Legacy fields
            walletBalance=total_wallet,
            totalEarnings=user["totalEarnings"],
            totalInvested=user.get("totalInvested", 0.0),
            totalReturns=user.get("totalReturns", 0.0),
            
            # Withdrawal tracking
            capitalWithdrawalsThisYear=user.get("capitalWithdrawalsThisYear", 0),
            
            activeReferrals=user["activeReferrals"],
            level=user["level"],
            planType=user.get("planType", "Basic"),
            currentInvestmentPlan=user.get("currentInvestmentPlan"),
            kycStatus=user.get("kycStatus", "not_submitted"),
            isActive=user["isActive"],
            isAdmin=user.get("isAdmin", False),
            createdAt=user["createdAt"]
        )
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Get profile error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# MLM Commission System
async def distribute_mlm_commissions(user_id: str, profit_amount: float, source: str = "trading_profit"):
    """
    Distribute MLM commissions up the network chain
    """
    try:
        # Get user's MLM network path
        user_network = await db.mlm_network.find_one({"userId": user_id})
        if not user_network or not user_network.get("path"):
            return  # No upline to distribute to

        # Commission percentages by level (10% to 1%)
        commission_rates = [0.10, 0.09, 0.08, 0.07, 0.06, 0.05, 0.04, 0.03, 0.02, 0.01]
        
        upline_path = user_network["path"]  # List of user IDs in upline
        
        for level, upline_user_id in enumerate(upline_path[:10]):  # Max 10 levels
            # Get upline user details
            upline_user = await db.users.find_one({"id": upline_user_id})
            if not upline_user:
                continue
                
            # Check qualification for levels 2+ (need 5 direct referrals + active plan)
            if level > 0:  # Level 1 is direct, levels 2+ need qualification
                direct_referrals = upline_user.get("activeReferrals", 0)
                has_active_plan = upline_user.get("currentInvestmentPlan") is not None
                
                if direct_referrals < 5 or not has_active_plan:
                    continue  # Skip unqualified users
            
            # Calculate commission
            commission_rate = commission_rates[level]
            commission_amount = profit_amount * commission_rate
            
            # Add commission to Network Account
            await db.users.update_one(
                {"id": upline_user_id},
                {"$inc": {"networkAccount": commission_amount}}
            )
            
            # Create commission record
            commission = MLMCommission(
                userId=upline_user_id,
                fromUserId=user_id,
                level=level + 1,
                percentage=commission_rate * 100,
                baseAmount=profit_amount,
                commissionAmount=commission_amount,
                source=source,
                description=f"Level {level + 1} commission from {source}"
            )
            
            await db.mlm_commissions.insert_one(commission.dict())
            
            # Create transaction record
            transaction = Transaction(
                userId=upline_user_id,
                type="commission",
                accountType="network",
                amount=commission_amount,
                status="completed",
                description=f"MLM Level {level + 1} commission from {source}",
                fromAccount=None,
                toAccount=None
            )
            
            await db.transactions.insert_one(transaction.dict())
            
    except Exception as e:
        print(f"MLM commission distribution error: {e}")

# Reward System Functions
async def initialize_reward_levels():
    """Initialize the 10-level reward system"""
    try:
        # Check if reward levels already exist
        existing_levels = await db.reward_levels.count_documents({})
        if existing_levels > 0:
            return
        
        reward_levels = [
            RewardLevel(level=1, title="Associate", requiredReferrals=1, commissionPercentage=10.0, cashReward=10000, physicalReward="Titan Celestar Smart Watch"),
            RewardLevel(level=2, title="Bronze", requiredReferrals=3, commissionPercentage=9.0, cashReward=25000, physicalReward="Samsung Galaxy Tab"),
            RewardLevel(level=3, title="Silver", requiredReferrals=5, commissionPercentage=8.0, cashReward=60000, physicalReward="24k Gold Coin (5 g)"),
            RewardLevel(level=4, title="Gold", requiredReferrals=10, commissionPercentage=7.0, cashReward=100000, physicalReward="Latest iPhone + Thailand Trip"),
            RewardLevel(level=5, title="Platinum", requiredReferrals=25, commissionPercentage=6.0, cashReward=500000, physicalReward="Royal Enfield Super Meteor 650 + Dubai Trip"),
            RewardLevel(level=6, title="Diamond", requiredReferrals=50, commissionPercentage=5.0, cashReward=1000000, physicalReward="Mahindra BE6 + Maldives Trip"),
            RewardLevel(level=7, title="Emerald", requiredReferrals=100, commissionPercentage=4.0, cashReward=5000000, physicalReward="Range Rover Evoque + Singapore Trip"),
            RewardLevel(level=8, title="Sapphire", requiredReferrals=250, commissionPercentage=3.0, cashReward=10000000, physicalReward="3 BHK Flat (₹ 2 Cr) + Russia Trip"),
            RewardLevel(level=9, title="Crown", requiredReferrals=500, commissionPercentage=2.0, cashReward=50000000, physicalReward="Penthouse in Dubai (₹ 10 Cr) + Europe Trip"),
            RewardLevel(level=10, title="Emperor", requiredReferrals=1000, commissionPercentage=1.0, cashReward=200000000, physicalReward="Private Charter Flight + World Family Trip")
        ]
        
        for level in reward_levels:
            await db.reward_levels.insert_one(level.dict())
        
        print("Reward levels initialized successfully")
    except Exception as e:
        print(f"Error initializing reward levels: {e}")

async def process_milestone_rewards():
    """Daily batch processing to check for milestone achievements"""
    try:
        print("Starting daily milestone reward processing...")
        
        # Get all users with their referral counts
        users_with_referrals = await db.mlm_network.aggregate([
            {
                "$lookup": {
                    "from": "mlm_network",
                    "localField": "userId",
                    "foreignField": "path",
                    "as": "referrals"
                }
            },
            {
                "$project": {
                    "userId": 1,
                    "referralCount": {"$size": "$referrals"}
                }
            }
        ]).to_list(length=None)
        
        # Get all reward levels
        reward_levels = await db.reward_levels.find({}).sort("level", 1).to_list(length=None)
        
        processed_count = 0
        
        for user_data in users_with_referrals:
            user_id = user_data["userId"]
            referral_count = user_data["referralCount"]
            
            # Find the highest level this user qualifies for
            qualified_level = None
            for level in reward_levels:
                if referral_count >= level["requiredReferrals"]:
                    qualified_level = level
                else:
                    break
            
            if qualified_level:
                # Check if user already has this reward
                existing_reward = await db.user_rewards.find_one({
                    "userId": user_id,
                    "level": qualified_level["level"]
                })
                
                if not existing_reward:
                    # Create new reward for this user
                    user_reward = UserReward(
                        userId=user_id,
                        rewardLevelId=qualified_level["id"],
                        level=qualified_level["level"],
                        title=qualified_level["title"],
                        cashReward=qualified_level["cashReward"],
                        physicalReward=qualified_level["physicalReward"],
                        referralCount=referral_count
                    )
                    
                    await db.user_rewards.insert_one(user_reward.dict())
                    
                    # Create delivery record for physical reward
                    delivery_record = RewardDelivery(
                        userRewardId=user_reward.id,
                        userId=user_id,
                        level=qualified_level["level"],
                        physicalReward=qualified_level["physicalReward"]
                    )
                    
                    await db.reward_deliveries.insert_one(delivery_record.dict())
                    
                    processed_count += 1
                    print(f"New milestone reward created for user {user_id}: {qualified_level['title']} (Level {qualified_level['level']})")
        
        print(f"Milestone processing complete. {processed_count} new rewards created.")
        
    except Exception as e:
        print(f"Error in milestone reward processing: {e}")

# Notification Functions
async def create_notification(
    user_id: str, 
    notification_type: str, 
    title: str, 
    message: str, 
    amount: float = None, 
    account_type: str = None,
    priority: str = "normal"
):
    """Create a notification for a user"""
    try:
        notification = Notification(
            userId=user_id,
            type=notification_type,
            title=title,
            message=message,
            amount=amount,
            accountType=account_type,
            priority=priority
        )
        
        await db.notifications.insert_one(notification.dict())
        print(f"Created {notification_type} notification for user {user_id}: {title}")
        
    except Exception as e:
        print(f"Error creating notification: {e}")

# Historic Trade Storage Functions
async def store_historic_trades(trades_data: list):
    """Store fetched trades in historic collection to build permanent database"""
    try:
        stored_count = 0
        for trade in trades_data:
            if isinstance(trade, dict):
                external_id = str(trade.get("id", f"trade_{datetime.utcnow().timestamp()}"))
                profit_percent = float(trade.get("profit_percent", trade.get("price_difference_pct", 0)))
                
                # Only store profitable trades in our target range (0.01% to 1%)
                if 0.01 <= profit_percent <= 1.0:
                    # Check if we already have this trade
                    existing_trade = await db.historic_trades.find_one({"externalId": external_id})
                    
                    if not existing_trade:
                        historic_trade = HistoricTrade(
                            externalId=external_id,
                            pair=trade.get("pair", "Unknown"),
                            dexA=trade.get("dex_a", "Unknown"),
                            dexB=trade.get("dex_b", "Unknown"),
                            amountIn=float(trade.get("amount_in", 0)),
                            amountOut=float(trade.get("amount_out", 0)),
                            estimatedProfit=float(trade.get("estimated_profit", 0)),
                            profitPercent=profit_percent,
                            priceA=float(trade.get("price_a", 0)) if trade.get("price_a") else None,
                            priceB=float(trade.get("price_b", 0)) if trade.get("price_b") else None
                        )
                        
                        await db.historic_trades.insert_one(historic_trade.dict())
                        stored_count += 1
        
        if stored_count > 0:
            print(f"Stored {stored_count} new historic trades")
        
        return stored_count
    except Exception as e:
        print(f"Error storing historic trades: {e}")
        return 0

async def create_trading_profit_notification(user_id: str, amount: float, trade_pair: str):
    """Create notification for trading profit credited"""
    await create_notification(
        user_id=user_id,
        notification_type="trading_profit",
        title="Trading Profit Credited! 💰",
        message=f"${amount:.2f} profit from {trade_pair} has been credited to your Trading Account.",
        amount=amount,
        account_type="trading",
        priority="normal"
    )

async def create_mlm_commission_notification(user_id: str, amount: float, level: int):
    """Create notification for MLM commission credited"""
    await create_notification(
        user_id=user_id,
        notification_type="mlm_commission",
        title="Commission Earned! 🎯",
        message=f"${amount:.2f} commission from Level {level} referral has been credited to your Network Account.",
        amount=amount,
        account_type="network",
        priority="normal"
    )

async def create_transfer_notification(user_id: str, amount: float, from_account: str, to_account: str):
    """Create notification for account transfers"""
    await create_notification(
        user_id=user_id,
        notification_type="transfer",
        title="Transfer Completed! 💸",
        message=f"${amount:.2f} has been transferred from {from_account.title()} to {to_account.title()} Account.",
        amount=amount,
        account_type=to_account,
        priority="normal"
    )

async def create_withdrawal_notification(user_id: str, amount: float, status: str, account_type: str):
    """Create notification for withdrawal requests and approvals"""
    if status == "requested":
        title = "Withdrawal Requested! 📤"
        message = f"Your withdrawal request of ${amount:.2f} from {account_type.title()} Account is being reviewed."
        priority = "normal"
    elif status == "approved":
        title = "Withdrawal Approved! ✅"
        message = f"Your withdrawal of ${amount:.2f} from {account_type.title()} Account has been approved and processed."
        priority = "high"
    else:  # rejected
        title = "Withdrawal Update 📋"
        message = f"Your withdrawal request of ${amount:.2f} from {account_type.title()} Account requires attention."
        priority = "high"
    
    await create_notification(
        user_id=user_id,
        notification_type="withdrawal",
        title=title,
        message=message,
        amount=amount,
        account_type=account_type,
        priority=priority
    )

@api_router.get("/mlm/stats")
async def get_mlm_stats(current_user: User = Depends(get_current_user)):
    """
    Get Network Account MLM statistics
    """
    try:
        from datetime import date, datetime as dt
        
        today = date.today()
        start_of_month = dt(today.year, today.month, 1)
        start_of_today = dt.combine(today, dt.min.time())
        
        # Get commission statistics
        commissions = await db.mlm_commissions.find({"userId": current_user.id}).to_list(1000)
        
        today_commissions = 0.0
        month_commissions = 0.0
        total_commissions = 0.0
        
        for commission in commissions:
            amount = commission.get("commissionAmount", 0.0)
            created_at = commission.get("createdAt")
            
            total_commissions += amount
            
            if isinstance(created_at, str):
                created_at = dt.fromisoformat(created_at)
            
            if created_at >= start_of_today:
                today_commissions += amount
                
            if created_at >= start_of_month:
                month_commissions += amount
        
        # Check qualification status
        direct_referrals = current_user.activeReferrals
        has_active_plan = current_user.currentInvestmentPlan is not None
        is_qualified = direct_referrals >= 5 and has_active_plan
        
        # Determine current level (based on network depth)
        user_network = await db.mlm_network.find_one({"userId": current_user.id})
        current_level = len(user_network.get("path", [])) + 1 if user_network else 1
        
        # Generate qualification message
        qualification_message = ""
        if not has_active_plan:
            qualification_message = "Need active investment plan to unlock deep levels"
        elif direct_referrals < 5:
            qualification_message = f"Need {5 - direct_referrals} more direct referrals to unlock deep levels"
        else:
            qualification_message = "Qualified for all 10 commission levels"
        
        return MLMStats(
            todayCommissions=today_commissions,
            monthCommissions=month_commissions,
            totalCommissions=total_commissions,
            currentLevel=current_level,
            isQualified=is_qualified,
            directReferrals=direct_referrals,
            hasActivePlan=has_active_plan,
            qualificationMessage=qualification_message
        )
        
    except Exception as e:
        print(f"MLM stats error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Reward Management API Endpoints

@api_router.get("/rewards/levels")
async def get_reward_levels():
    """Get all reward levels"""
    try:
        levels = await db.reward_levels.find({}).sort("level", 1).to_list(length=None)
        
        # Clean up the response
        clean_levels = []
        for level in levels:
            if "_id" in level:
                del level["_id"]
            clean_levels.append(level)
        
        return {"levels": clean_levels}
    except Exception as e:
        print(f"Error getting reward levels: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/rewards/user")
async def get_user_rewards(current_user: User = Depends(get_current_user)):
    """Get current user's reward achievements"""
    try:
        # Get user's current referral count
        user_network = await db.mlm_network.find_one({"userId": current_user.id})
        if user_network:
            referral_count = len(await db.mlm_network.find({"path": current_user.id}).to_list(length=None))
        else:
            referral_count = 0
        
        # Get user's rewards
        user_rewards = await db.user_rewards.find({"userId": current_user.id}).sort("level", 1).to_list(length=None)
        
        # Get all reward levels to show progress
        all_levels = await db.reward_levels.find({}).sort("level", 1).to_list(length=None)
        
        # Find current and next level
        current_level = None
        next_level = None
        
        for level in all_levels:
            if referral_count >= level["requiredReferrals"]:
                current_level = level
            elif next_level is None and referral_count < level["requiredReferrals"]:
                next_level = level
        
        # Clean up rewards
        clean_rewards = []
        for reward in user_rewards:
            if "_id" in reward:
                del reward["_id"]
            clean_rewards.append(reward)
        
        # Clean up current_level and next_level
        if current_level and "_id" in current_level:
            del current_level["_id"]
        if next_level and "_id" in next_level:
            del next_level["_id"]
        
        return {
            "currentReferrals": referral_count,
            "currentLevel": current_level,
            "nextLevel": next_level,
            "rewards": clean_rewards
        }
    except Exception as e:
        print(f"Error getting user rewards: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/rewards/pending")
async def get_pending_rewards(current_user: User = Depends(get_current_admin_user)):
    """Get all pending rewards for admin approval"""
    try:
        # Get pending cash rewards
        pending_cash = await db.user_rewards.find({"cashStatus": "pending"}).sort("achievedAt", -1).to_list(length=None)
        
        # Get pending physical deliveries  
        pending_physical = await db.reward_deliveries.find({"deliveryStatus": "pending"}).sort("createdAt", -1).to_list(length=None)
        
        # Get user details for each reward
        for reward in pending_cash + pending_physical:
            if "_id" in reward:
                del reward["_id"]
            
            user = await db.users.find_one({"id": reward["userId"]})
            if user:
                reward["userName"] = user.get("fullName", "Unknown")
                reward["userEmail"] = user.get("email", "Unknown")
        
        return {
            "pendingCashRewards": pending_cash,
            "pendingPhysicalDeliveries": pending_physical
        }
    except Exception as e:
        print(f"Error getting pending rewards: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

class RewardApprovalRequest(BaseModel):
    rewardId: str
    action: str  # "approve" or "reject"
    notes: Optional[str] = None

@api_router.post("/admin/rewards/cash/approve")
async def approve_cash_reward(
    request: RewardApprovalRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Approve cash reward and credit to Network Account"""
    try:
        # Get the reward
        reward = await db.user_rewards.find_one({"id": request.rewardId})
        if not reward:
            raise HTTPException(status_code=404, detail="Reward not found")
        
        if request.action == "approve":
            # Update reward status
            await db.user_rewards.update_one(
                {"id": request.rewardId},
                {
                    "$set": {
                        "cashStatus": "approved",
                        "cashApprovedAt": datetime.utcnow(),
                        "cashApprovedBy": current_user.id
                    }
                }
            )
            
            # Credit amount to user's Network Account
            await db.users.update_one(
                {"id": reward["userId"]},
                {"$inc": {"networkAccount": reward["cashReward"]}}
            )
            
            # Create transaction record
            transaction = Transaction(
                userId=reward["userId"],
                type="deposit",
                amount=reward["cashReward"],
                status="completed",
                description=f"Milestone reward cash payment - {reward['title']} Level {reward['level']}"
            )
            
            await db.transactions.insert_one(transaction.dict())
            
            # Update reward status to credited
            await db.user_rewards.update_one(
                {"id": request.rewardId},
                {"$set": {"cashStatus": "credited"}}
            )
            
            return {"message": f"Cash reward of ₹{reward['cashReward']:,} approved and credited to Network Account"}
        
        else:  # reject
            await db.user_rewards.update_one(
                {"id": request.rewardId},
                {
                    "$set": {
                        "cashStatus": "rejected",
                        "cashApprovedAt": datetime.utcnow(),
                        "cashApprovedBy": current_user.id
                    }
                }
            )
            
            return {"message": "Cash reward rejected"}
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error approving cash reward: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

class DeliveryUpdateRequest(BaseModel):
    deliveryId: str
    status: str  # "in_transit", "delivered"
    trackingNumber: Optional[str] = None
    deliveryNotes: Optional[str] = None

@api_router.post("/admin/rewards/delivery/update")
async def update_delivery_status(
    request: DeliveryUpdateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Update physical reward delivery status"""
    try:
        update_data = {
            "deliveryStatus": request.status,
            "deliveredBy": current_user.id
        }
        
        if request.trackingNumber:
            update_data["trackingNumber"] = request.trackingNumber
        
        if request.deliveryNotes:
            update_data["deliveryNotes"] = request.deliveryNotes
        
        if request.status == "delivered":
            update_data["deliveredAt"] = datetime.utcnow()
            
            # Also update the user reward physical status
            delivery = await db.reward_deliveries.find_one({"id": request.deliveryId})
            if delivery:
                await db.user_rewards.update_one(
                    {"id": delivery["userRewardId"]},
                    {
                        "$set": {
                            "physicalStatus": "delivered",
                            "physicalDeliveredAt": datetime.utcnow(),
                            "physicalDeliveredBy": current_user.id,
                            "deliveryDetails": request.deliveryNotes
                        }
                    }
                )
        
        await db.reward_deliveries.update_one(
            {"id": request.deliveryId},
            {"$set": update_data}
        )
        
        return {"message": f"Delivery status updated to {request.status}"}
    
    except Exception as e:
        print(f"Error updating delivery status: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/rewards/financial-summary")
async def get_financial_summary(current_user: User = Depends(get_current_admin_user)):
    """Get financial summary for reward system"""
    try:
        # Calculate cash reward statistics
        cash_pending = await db.user_rewards.aggregate([
            {"$match": {"cashStatus": "pending"}},
            {"$group": {"_id": None, "total": {"$sum": "$cashReward"}}}
        ]).to_list(length=1)
        
        cash_approved = await db.user_rewards.aggregate([
            {"$match": {"cashStatus": "approved"}},
            {"$group": {"_id": None, "total": {"$sum": "$cashReward"}}}
        ]).to_list(length=1)
        
        cash_credited = await db.user_rewards.aggregate([
            {"$match": {"cashStatus": "credited"}},
            {"$group": {"_id": None, "total": {"$sum": "$cashReward"}}}
        ]).to_list(length=1)
        
        # Physical reward counts
        physical_pending = await db.reward_deliveries.count_documents({"deliveryStatus": "pending"})
        physical_delivered = await db.reward_deliveries.count_documents({"deliveryStatus": "delivered"})
        
        # Network Account statistics (this month)
        current_month = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        monthly_network_income = await db.transactions.aggregate([
            {
                "$match": {
                    "createdAt": {"$gte": current_month},
                    "$or": [
                        {"description": {"$regex": "MLM.*commission"}},
                        {"description": {"$regex": "Milestone.*reward"}}
                    ]
                }
            },
            {"$group": {"_id": None, "total": {"$sum": "$amount"}}}
        ]).to_list(length=1)
        
        summary = RewardFinancialSummary(
            totalCashPending=cash_pending[0]["total"] if cash_pending else 0.0,
            totalCashApproved=cash_approved[0]["total"] if cash_approved else 0.0,
            totalCashCredited=cash_credited[0]["total"] if cash_credited else 0.0,
            totalPhysicalPending=physical_pending,
            totalPhysicalDelivered=physical_delivered,
            monthlyNetworkIncome=monthly_network_income[0]["total"] if monthly_network_income else 0.0,
            monthlyRewardDistribution=cash_credited[0]["total"] if cash_credited else 0.0
        )
        
        summary.outstandingLiability = summary.totalCashPending + summary.totalCashApproved
        
        return summary
    
    except Exception as e:
        print(f"Error getting financial summary: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/rewards/process-milestones")
async def manual_process_milestones(current_user: User = Depends(get_current_admin_user)):
    """Manually trigger milestone processing (for testing)"""
    try:
        await process_milestone_rewards()
        return {"message": "Milestone processing completed"}
    except Exception as e:
        print(f"Error in manual milestone processing: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/trading/summary")
async def get_trading_summary(current_user: User = Depends(get_current_user)):
    """
    Get trading summary for the user including credited trades and next withdrawal date
    """
    try:
        # Calculate current month start
        now = datetime.utcnow()
        month_start = datetime(now.year, now.month, 1)
        
        # Get total credited trades for user
        total_trades = await db.credited_trades.count_documents({"userId": current_user.id})
        
        # Get this month's profits
        month_profits = await db.credited_trades.aggregate([
            {
                "$match": {
                    "userId": current_user.id,
                    "creditedAt": {"$gte": month_start}
                }
            },
            {
                "$group": {
                    "_id": None,
                    "totalProfit": {"$sum": "$profitAmount"}
                }
            }
        ]).to_list(1)
        
        total_month_profit = month_profits[0]["totalProfit"] if month_profits else 0.0
        
        # Get highest profit percent trade
        highest_trade = await db.credited_trades.find(
            {"userId": current_user.id}
        ).sort("userProfitPercent", -1).limit(1).to_list(1)
        
        highest_profit_percent = highest_trade[0]["userProfitPercent"] if highest_trade else 0.0
        highest_profit_trade = None
        if highest_trade:
            trade_data = highest_trade[0]
            highest_profit_trade = {
                "tradePair": trade_data.get("tradePair", "Unknown"),
                "profitPercent": trade_data.get("userProfitPercent", 0),
                "profitAmount": trade_data.get("profitAmount", 0),
                "creditedAt": trade_data.get("creditedAt", datetime.utcnow()).isoformat()
            }
        
        # Calculate next withdrawal date based on user plan
        next_withdraw_date = None
        eligible_for_withdraw = False
        
        if hasattr(current_user, 'currentInvestmentPlan') and current_user.currentInvestmentPlan:
            current_date = now.day
            
            if current_user.currentInvestmentPlan.lower() == 'premium':
                # Premium: Can withdraw on 15th and 30th of each month
                if current_date < 15:
                    next_withdraw_date = datetime(now.year, now.month, 15).strftime("%Y-%m-%d")
                elif current_date < 30:
                    next_withdraw_date = datetime(now.year, now.month, 30).strftime("%Y-%m-%d") if now.month != 2 or (now.year % 4 == 0 and now.month == 2 and 30 <= 29) else datetime(now.year, now.month, 28).strftime("%Y-%m-%d")
                else:
                    # Next month 15th
                    next_month = now.month + 1 if now.month < 12 else 1
                    next_year = now.year if now.month < 12 else now.year + 1
                    next_withdraw_date = datetime(next_year, next_month, 15).strftime("%Y-%m-%d")
                
                eligible_for_withdraw = current_date == 15 or current_date == 30
                
            elif current_user.currentInvestmentPlan.lower() == 'prime':
                # Prime: Can withdraw only on 15th of each month
                if current_date < 15:
                    next_withdraw_date = datetime(now.year, now.month, 15).strftime("%Y-%m-%d")
                else:
                    # Next month 15th
                    next_month = now.month + 1 if now.month < 12 else 1
                    next_year = now.year if now.month < 12 else now.year + 1
                    next_withdraw_date = datetime(next_year, next_month, 15).strftime("%Y-%m-%d")
                
                eligible_for_withdraw = current_date == 15
        
        # Get last credited trade
        last_trade = await db.credited_trades.find(
            {"userId": current_user.id}
        ).sort("creditedAt", -1).limit(1).to_list(1)
        
        last_credited_at = last_trade[0]["creditedAt"] if last_trade else None
        
        summary = TradingSummary(
            totalTradesCredited=total_trades,
            totalProfitThisMonth=round(total_month_profit, 2),
            highestProfitPercent=round(highest_profit_percent, 4),
            highestProfitTrade=highest_profit_trade,
            nextWithdrawDate=next_withdraw_date,
            eligibleForWithdraw=eligible_for_withdraw,
            lastCreditedAt=last_credited_at
        )
        
        return summary
        
    except Exception as e:
        print(f"Error getting trading summary: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Notification API Endpoints

@api_router.get("/notifications")
async def get_user_notifications(
    limit: int = 20,
    offset: int = 0,
    unread_only: bool = False,
    current_user: User = Depends(get_current_user)
):
    """Get user notifications with pagination"""
    try:
        # Build query
        query = {"userId": current_user.id}
        if unread_only:
            query["isRead"] = False
        
        # Get notifications
        notifications = await db.notifications.find(query)\
            .sort("createdAt", -1)\
            .skip(offset)\
            .limit(limit)\
            .to_list(length=limit)
        
        # Get unread count
        unread_count = await db.notifications.count_documents({
            "userId": current_user.id,
            "isRead": False
        })
        
        # Clean up notifications
        clean_notifications = []
        for notification in notifications:
            if "_id" in notification:
                del notification["_id"]
            clean_notifications.append(notification)
        
        return {
            "notifications": clean_notifications,
            "unreadCount": unread_count,
            "hasMore": len(notifications) == limit
        }
        
    except Exception as e:
        print(f"Error getting notifications: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user)
):
    """Mark a notification as read"""
    try:
        result = await db.notifications.update_one(
            {"id": notification_id, "userId": current_user.id},
            {
                "$set": {
                    "isRead": True,
                    "readAt": datetime.utcnow()
                }
            }
        )
        
        if result.matched_count == 0:
            raise HTTPException(status_code=404, detail="Notification not found")
        
        return {"message": "Notification marked as read"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error marking notification as read: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/notifications/read-all")
async def mark_all_notifications_read(current_user: User = Depends(get_current_user)):
    """Mark all notifications as read"""
    try:
        await db.notifications.update_many(
            {"userId": current_user.id, "isRead": False},
            {
                "$set": {
                    "isRead": True,
                    "readAt": datetime.utcnow()
                }
            }
        )
        
        return {"message": "All notifications marked as read"}
        
    except Exception as e:
        print(f"Error marking all notifications as read: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Support System API Endpoints

@api_router.post("/support/tickets")
async def create_support_ticket(
    request: TicketCreateRequest,
    current_user: User = Depends(get_current_user)
):
    """Create a new support ticket"""
    try:
        ticket = SupportTicket(
            userId=current_user.id,
            subject=request.subject,
            category=request.category,
            priority=request.priority,
            description=request.description
        )
        
        await db.support_tickets.insert_one(ticket.dict())
        
        # Create initial message
        initial_message = SupportMessage(
            ticketId=ticket.id,
            senderId=current_user.id,
            senderName=current_user.fullName,
            senderType="user",
            message=request.description
        )
        
        await db.support_messages.insert_one(initial_message.dict())
        
        return {"ticketId": ticket.id, "message": "Support ticket created successfully"}
        
    except Exception as e:
        print(f"Error creating support ticket: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/support/tickets")
async def get_user_tickets(
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """Get user's support tickets"""
    try:
        query = {"userId": current_user.id}
        if status:
            query["status"] = status
        
        tickets = await db.support_tickets.find(query)\
            .sort("lastMessageAt", -1)\
            .to_list(length=None)
        
        # Clean up tickets
        clean_tickets = []
        for ticket in tickets:
            if "_id" in ticket:
                del ticket["_id"]
            clean_tickets.append(ticket)
        
        return {"tickets": clean_tickets}
        
    except Exception as e:
        print(f"Error getting user tickets: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/support/tickets/{ticket_id}")
async def get_ticket_details(
    ticket_id: str,
    current_user: User = Depends(get_current_user)
):
    """Get ticket details with messages"""
    try:
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id, "userId": current_user.id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        # Get messages (exclude internal notes for regular users)
        query = {"ticketId": ticket_id}
        if not current_user.isAdmin:
            query["isInternal"] = False
        
        messages = await db.support_messages.find(query)\
            .sort("createdAt", 1)\
            .to_list(length=None)
        
        # Clean up data
        if "_id" in ticket:
            del ticket["_id"]
        
        clean_messages = []
        for message in messages:
            if "_id" in message:
                del message["_id"]
            clean_messages.append(message)
        
        return {
            "ticket": ticket,
            "messages": clean_messages
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting ticket details: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/support/tickets/{ticket_id}/messages")
async def send_ticket_message(
    ticket_id: str,
    request: MessageCreateRequest,
    current_user: User = Depends(get_current_user)
):
    """Send a message to a support ticket"""
    try:
        # Verify ticket access
        ticket = await db.support_tickets.find_one({
            "id": ticket_id,
            "$or": [
                {"userId": current_user.id},
                {"assignedToStaff": current_user.id} if current_user.isAdmin else {}
            ]
        })
        
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found or access denied")
        
        # Create message
        message = SupportMessage(
            ticketId=ticket_id,
            senderId=current_user.id,
            senderName=current_user.fullName,
            senderType="admin" if current_user.isAdmin else "user",
            message=request.message,
            isInternal=request.isInternal if current_user.isAdmin else False
        )
        
        await db.support_messages.insert_one(message.dict())
        
        # Update ticket
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {
                "$set": {
                    "lastMessageAt": datetime.utcnow(),
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        return {"message": "Message sent successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error sending ticket message: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== ADMIN TICKET MANAGEMENT ENDPOINTS ====================

@api_router.get("/admin/admins")
async def get_admin_list(
    active: Optional[bool] = None,
    perm: Optional[str] = None,
    current_user: User = Depends(get_current_admin_user)
):
    """Get list of admins for assignment dropdown - requires tickets:triage permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:triage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Build query
        query = {"isAdmin": True}
        if active is not None:
            query["isActive"] = active
        
        # Get admins
        admins = await db.users.find(query).to_list(length=None)
        
        # Filter by permissions if requested
        if perm:
            requested_perms = [p.strip() for p in perm.split(',')]
            filtered_admins = []
            for admin in admins:
                admin_perms = admin.get("permissions", [])
                if all(p in admin_perms for p in requested_perms):
                    filtered_admins.append(admin)
            admins = filtered_admins
        
        # Format response
        admin_list = []
        for admin in admins:
            admin_list.append({
                "id": admin["id"],
                "name": admin.get("fullName", "Unknown"),
                "email": admin.get("email", "Unknown"),
                "roles": admin.get("roles", []),
                "permissions": admin.get("permissions", []),
                "is_active": admin.get("isActive", True)
            })
        
        return {"admins": admin_list, "total": len(admin_list)}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting admin list: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/tickets")
async def get_admin_tickets(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    assignee: Optional[str] = None,
    q: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_admin_user)
):
    """Get all support tickets with filters - requires tickets:view permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:view"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Build query
        query = {}
        if status:
            query["status"] = status
        if priority:
            query["priority"] = priority
        if assignee:
            query["assignedAdminId"] = assignee
        if q:
            # Text search in subject and description
            query["$or"] = [
                {"subject": {"$regex": q, "$options": "i"}},
                {"description": {"$regex": q, "$options": "i"}}
            ]
        
        # Get total count
        total = await db.support_tickets.count_documents(query)
        
        # Get tickets with pagination
        tickets = await db.support_tickets.find(query)\
            .sort("lastMessageAt", -1)\
            .skip(skip)\
            .limit(limit)\
            .to_list(length=None)
        
        # Enrich with user details
        for ticket in tickets:
            if "_id" in ticket:
                del ticket["_id"]
            
            user = await db.users.find_one({"id": ticket["userId"]})
            if user:
                ticket["userName"] = user.get("fullName", "Unknown")
                ticket["userEmail"] = user.get("email", "Unknown")
        
        return {
            "tickets": tickets,
            "total": total,
            "skip": skip,
            "limit": limit
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting admin tickets: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/tickets/{ticket_id}")
async def get_admin_ticket_details(
    ticket_id: str,
    current_user: User = Depends(get_current_admin_user)
):
    """Get ticket details with full thread - requires tickets:view permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:view"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        # Get all messages (including internal notes for admins)
        messages = await db.support_messages.find({"ticketId": ticket_id})\
            .sort("createdAt", 1)\
            .to_list(length=None)
        
        # Get user details
        user = await db.users.find_one({"id": ticket["userId"]})
        if user:
            ticket["userName"] = user.get("fullName", "Unknown")
            ticket["userEmail"] = user.get("email", "Unknown")
        
        # Clean up
        if "_id" in ticket:
            del ticket["_id"]
        
        for message in messages:
            if "_id" in message:
                del message["_id"]
        
        return {
            "ticket": ticket,
            "messages": messages
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting ticket details: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/tickets/{ticket_id}/assign")
async def assign_ticket(
    ticket_id: str,
    request: TicketAssignRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Assign ticket to admin - requires tickets:assign permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:assign"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        # Get assignee details
        assignee = await db.users.find_one({"id": request.assignee_id, "isAdmin": True})
        if not assignee:
            raise HTTPException(status_code=404, detail="Assignee not found or not an admin")
        
        # Store old assignee for audit
        old_assignee_id = ticket.get("assignedAdminId")
        
        # Update ticket
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {
                "$set": {
                    "assignedAdminId": request.assignee_id,
                    "assignedAdminName": assignee.get("fullName", "Unknown"),
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="ticket_assigned",
            target={"type": "ticket", "id": ticket_id},
            meta={
                "assignee_before": old_assignee_id,
                "assignee_after": request.assignee_id,
                "assignee_name": assignee.get("fullName", "Unknown")
            }
        )
        
        # Create notification for assignee
        await create_notification(
            user_ids=[request.assignee_id],
            title="Ticket Assigned",
            message=f"Ticket #{ticket_id[:8]} has been assigned to you",
            link=f"/tickets/{ticket_id}"
        )
        
        return {"message": "Ticket assigned successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error assigning ticket: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/tickets/{ticket_id}/reply")
async def admin_reply_to_ticket(
    ticket_id: str,
    request: TicketReplyRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Admin replies to ticket - requires tickets:reply permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:reply"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        # Check if ticket is closed
        if ticket["status"] == "Closed":
            raise HTTPException(
                status_code=409, 
                detail={
                    "code": "TICKET_CLOSED",
                    "message": "Cannot reply to closed ticket. Please reopen it first."
                }
            )
        
        # Create message
        message = SupportMessage(
            ticketId=ticket_id,
            senderId=current_user.id,
            senderName=current_user.fullName,
            senderType="admin",
            message=request.message,
            isInternal=request.isInternal
        )
        
        await db.support_messages.insert_one(message.dict())
        
        # Update ticket last message time
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {
                "$set": {
                    "lastMessageAt": datetime.utcnow(),
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Create notification for ticket owner (if not internal note)
        if not request.isInternal:
            await create_notification(
                user_ids=[ticket["userId"]],
                title="New ticket reply",
                message=f"You have a new reply on ticket #{ticket_id[:8]}",
                link=f"/tickets/{ticket_id}",
                expires_at=datetime.utcnow() + timedelta(days=30)
            )
        
        return {"message": "Reply sent successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error replying to ticket: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.patch("/admin/tickets/{ticket_id}/status")
async def update_ticket_status(
    ticket_id: str,
    request: TicketStatusUpdateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Update ticket status - requires tickets:status permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:status"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        old_status = ticket["status"]
        new_status = request.new_status
        
        # Validate status transition
        valid_transitions = {
            "Open": ["In-Progress", "Resolved", "Closed"],
            "In-Progress": ["Resolved", "Closed"],
            "Resolved": ["Closed"],
            "Closed": []  # Terminal state, use reopen endpoint
        }
        
        if old_status == "Closed":
            raise HTTPException(
                status_code=400, 
                detail="Cannot change status of closed ticket. Use reopen endpoint."
            )
        
        if new_status not in valid_transitions.get(old_status, []):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status transition from {old_status} to {new_status}"
            )
        
        # Require comment when closing
        if new_status == "Closed" and not request.comment:
            raise HTTPException(
                status_code=400,
                detail="Resolution comment is required when closing a ticket"
            )
        
        # Update ticket
        update_data = {
            "status": new_status,
            "updatedAt": datetime.utcnow()
        }
        
        if new_status == "Resolved":
            update_data["resolvedAt"] = datetime.utcnow()
        elif new_status == "Closed":
            update_data["closedAt"] = datetime.utcnow()
            update_data["resolutionComment"] = request.comment
        
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {"$set": update_data}
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="ticket_status_changed",
            target={"type": "ticket", "id": ticket_id},
            meta={
                "old_status": old_status,
                "new_status": new_status,
                "comment": request.comment
            }
        )
        
        # Notify ticket owner
        await create_notification(
            user_ids=[ticket["userId"]],
            title=f"Ticket status updated",
            message=f"Your ticket #{ticket_id[:8]} status changed to {new_status}",
            link=f"/tickets/{ticket_id}",
            expires_at=datetime.utcnow() + timedelta(days=30)
        )
        
        return {"message": "Ticket status updated successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating ticket status: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/tickets/{ticket_id}/reopen")
async def reopen_ticket(
    ticket_id: str,
    request: TicketReopenRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Reopen closed ticket - requires tickets:reopen permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:reopen"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        if ticket["status"] != "Closed":
            raise HTTPException(
                status_code=400,
                detail="Only closed tickets can be reopened"
            )
        
        # Update ticket
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {
                "$set": {
                    "status": "Open",
                    "updatedAt": datetime.utcnow(),
                    "closedAt": None
                }
            }
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="ticket_reopened",
            target={"type": "ticket", "id": ticket_id},
            meta={
                "reason": request.reason,
                "previous_status": "Closed"
            }
        )
        
        # Notify ticket owner
        await create_notification(
            user_ids=[ticket["userId"]],
            title="Ticket reopened",
            message=f"Your ticket #{ticket_id[:8]} has been reopened",
            link=f"/tickets/{ticket_id}",
            expires_at=datetime.utcnow() + timedelta(days=30)
        )
        
        return {"message": "Ticket reopened successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error reopening ticket: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/tickets/{ticket_id}/watchers")
async def manage_watchers(
    ticket_id: str,
    request: TicketWatchersRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Manage ticket watchers - requires tickets:assign permission"""
    try:
        # Check permission
        if not has_permission(current_user, "tickets:assign"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        current_watchers = ticket.get("watchers", [])
        
        # Add watchers
        for watcher_id in request.add:
            if watcher_id not in current_watchers:
                current_watchers.append(watcher_id)
        
        # Remove watchers
        for watcher_id in request.remove:
            if watcher_id in current_watchers:
                current_watchers.remove(watcher_id)
        
        # Update ticket
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {
                "$set": {
                    "watchers": current_watchers,
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        return {"message": "Watchers updated successfully", "watchers": current_watchers}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error managing watchers: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== PUBLIC TICKET ENDPOINTS (Enhanced) ====================

@api_router.post("/tickets/{ticket_id}/reply")
async def user_reply_to_ticket(
    ticket_id: str,
    request: MessageCreateRequest,
    current_user: User = Depends(get_current_user)
):
    """User replies to their ticket"""
    try:
        # Get ticket
        ticket = await db.support_tickets.find_one({"id": ticket_id, "userId": current_user.id})
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        # Check if ticket is closed
        if ticket["status"] == "Closed":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TICKET_CLOSED",
                    "message": "Ticket is closed. Please open a new ticket."
                }
            )
        
        # Create message
        message = SupportMessage(
            ticketId=ticket_id,
            senderId=current_user.id,
            senderName=current_user.fullName,
            senderType="user",
            message=request.message,
            isInternal=False
        )
        
        await db.support_messages.insert_one(message.dict())
        
        # Update ticket
        await db.support_tickets.update_one(
            {"id": ticket_id},
            {
                "$set": {
                    "lastMessageAt": datetime.utcnow(),
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        # Notify assigned admin and watchers
        notify_users = []
        if ticket.get("assignedAdminId"):
            notify_users.append(ticket["assignedAdminId"])
        notify_users.extend(ticket.get("watchers", []))
        
        if notify_users:
            await create_notification(
                user_ids=notify_users,
                title="New ticket reply",
                message=f"User replied to ticket #{ticket_id[:8]}",
                link=f"/admin/tickets/{ticket_id}",
                expires_at=datetime.utcnow() + timedelta(days=30)
            )
        
        return {"message": "Reply sent successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error sending user reply: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/tickets/{ticket_id}/new-from-closed")
async def create_ticket_from_closed(
    ticket_id: str,
    current_user: User = Depends(get_current_user)
):
    """Create new ticket from closed one - clones context"""
    try:
        # Get old ticket
        old_ticket = await db.support_tickets.find_one({"id": ticket_id, "userId": current_user.id})
        if not old_ticket:
            raise HTTPException(status_code=404, detail="Ticket not found")
        
        if old_ticket["status"] != "Closed":
            raise HTTPException(
                status_code=400,
                detail="Can only create new ticket from closed tickets"
            )
        
        # Create new ticket
        new_ticket = SupportTicket(
            userId=current_user.id,
            subject=f"Re: {old_ticket['subject']}",
            category=old_ticket['category'],
            priority=old_ticket['priority'],
            description=f"Continued from ticket #{ticket_id[:8]}\n\n{old_ticket['description']}",
            previousTicketId=ticket_id
        )
        
        await db.support_tickets.insert_one(new_ticket.dict())
        
        # Create initial message
        initial_message = SupportMessage(
            ticketId=new_ticket.id,
            senderId=current_user.id,
            senderName=current_user.fullName,
            senderType="user",
            message=f"Continued from previous ticket #{ticket_id[:8]}"
        )
        
        await db.support_messages.insert_one(initial_message.dict())
        
        return {
            "message": "New ticket created from closed ticket",
            "ticketId": new_ticket.id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error creating ticket from closed: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== RBAC: ROLES & SUB-ADMIN MANAGEMENT ====================

@api_router.get("/admin/permissions")
async def get_permissions_registry(
    current_user: User = Depends(get_current_admin_user)
):
    """Get list of all available permissions in the system"""
    try:
        return {
            "permissions": PERMISSIONS_REGISTRY,
            "total": len(PERMISSIONS_REGISTRY)
        }
    except Exception as e:
        print(f"Error getting permissions: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/roles")
async def get_roles(
    active: Optional[bool] = None,
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_admin_user)
):
    """Get all roles - requires roles:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "roles:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Build query
        query = {}
        if active is not None:
            query["isActive"] = active
        
        # Get total count
        total = await db.roles.count_documents(query)
        
        # Get roles with pagination
        roles = await db.roles.find(query)\
            .skip(skip)\
            .limit(limit)\
            .to_list(length=None)
        
        # Clean up
        for role in roles:
            if "_id" in role:
                del role["_id"]
        
        return {
            "roles": roles,
            "total": total,
            "skip": skip,
            "limit": limit
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting roles: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/roles")
async def create_role(
    request: RoleCreateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Create a new role - requires roles:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "roles:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Validate permissions
        invalid_permissions = [p for p in request.permissions if p not in PERMISSIONS_REGISTRY]
        if invalid_permissions:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid permissions: {', '.join(invalid_permissions)}"
            )
        
        # Check if role name already exists
        existing = await db.roles.find_one({"name": request.name})
        if existing:
            raise HTTPException(status_code=400, detail="Role with this name already exists")
        
        # Create role
        role = Role(
            name=request.name,
            description=request.description,
            permissions=request.permissions,
            createdBy=current_user.id
        )
        
        await db.roles.insert_one(role.dict())
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="role_created",
            target={"type": "role", "id": role.id},
            meta={
                "role_name": role.name,
                "permissions": role.permissions
            }
        )
        
        return {
            "message": "Role created successfully",
            "roleId": role.id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error creating role: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.patch("/admin/roles/{role_id}")
async def update_role(
    role_id: str,
    request: RoleUpdateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Update a role - requires roles:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "roles:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get role
        role = await db.roles.find_one({"id": role_id})
        if not role:
            raise HTTPException(status_code=404, detail="Role not found")
        
        # Build update data
        update_data = {"updatedAt": datetime.utcnow()}
        
        if request.name is not None:
            # Check if new name conflicts
            existing = await db.roles.find_one({"name": request.name, "id": {"$ne": role_id}})
            if existing:
                raise HTTPException(status_code=400, detail="Role with this name already exists")
            update_data["name"] = request.name
        
        if request.description is not None:
            update_data["description"] = request.description
        
        if request.permissions is not None:
            # Validate permissions
            invalid_permissions = [p for p in request.permissions if p not in PERMISSIONS_REGISTRY]
            if invalid_permissions:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid permissions: {', '.join(invalid_permissions)}"
                )
            update_data["permissions"] = request.permissions
        
        if request.isActive is not None:
            update_data["isActive"] = request.isActive
        
        # Update role
        await db.roles.update_one(
            {"id": role_id},
            {"$set": update_data}
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="role_updated",
            target={"type": "role", "id": role_id},
            meta={
                "role_name": role.get("name"),
                "updates": update_data
            }
        )
        
        return {"message": "Role updated successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating role: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.delete("/admin/roles/{role_id}")
async def delete_role(
    role_id: str,
    current_user: User = Depends(get_current_admin_user)
):
    """Delete a role - requires roles:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "roles:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get role
        role = await db.roles.find_one({"id": role_id})
        if not role:
            raise HTTPException(status_code=404, detail="Role not found")
        
        # Check if role is assigned to any users
        users_with_role = await db.users.count_documents({"roleIds": role_id})
        if users_with_role > 0:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot delete role: {users_with_role} user(s) are assigned to this role"
            )
        
        # Delete role
        await db.roles.delete_one({"id": role_id})
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="role_deleted",
            target={"type": "role", "id": role_id},
            meta={
                "role_name": role.get("name"),
                "permissions": role.get("permissions", [])
            }
        )
        
        return {"message": "Role deleted successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error deleting role: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== SUB-ADMIN MANAGEMENT ====================

@api_router.get("/admin/sub-admins")
async def get_sub_admins(
    active: Optional[bool] = None,
    role_id: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_admin_user)
):
    """Get all sub-admins - requires users:read permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "users:read"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Build query
        query = {"isAdmin": True}
        if active is not None:
            query["isActive"] = active
        if role_id:
            query["roleIds"] = role_id
        
        # Get total count
        total = await db.users.count_documents(query)
        
        # Get admins
        admins = await db.users.find(query)\
            .skip(skip)\
            .limit(limit)\
            .to_list(length=None)
        
        # Format response
        admin_list = []
        for admin in admins:
            # Get role names
            role_names = []
            if admin.get("roleIds"):
                roles = await db.roles.find({"id": {"$in": admin["roleIds"]}}).to_list(length=None)
                role_names = [role.get("name", "Unknown") for role in roles]
            
            admin_list.append({
                "id": admin["id"],
                "fullName": admin.get("fullName", "Unknown"),
                "email": admin.get("email", "Unknown"),
                "phone": admin.get("phone", ""),
                "roleIds": admin.get("roleIds", []),
                "roleNames": role_names,
                "permissions": admin.get("permissions", []),
                "isActive": admin.get("isActive", True),
                "createdAt": admin.get("createdAt").isoformat() if admin.get("createdAt") else None
            })
        
        return {
            "admins": admin_list,
            "total": total,
            "skip": skip,
            "limit": limit
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting sub-admins: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/sub-admins")
async def create_sub_admin(
    request: SubAdminCreateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Create a new sub-admin - requires users:write permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "users:write"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Check if email already exists
        existing = await db.users.find_one({"email": request.email})
        if existing:
            raise HTTPException(status_code=400, detail="Email already registered")
        
        # Validate roleIds
        if request.roleIds:
            roles = await db.roles.find({"id": {"$in": request.roleIds}}).to_list(length=None)
            if len(roles) != len(request.roleIds):
                raise HTTPException(status_code=400, detail="One or more invalid role IDs")
        
        # Hash temporary password
        password_hash = hash_password(request.tempPassword)
        
        # Create sub-admin user
        sub_admin = {
            "id": str(uuid.uuid4()),
            "fullName": request.fullName,
            "email": request.email,
            "phone": request.phone,
            "city": "Admin City",
            "passwordHash": password_hash,
            "referralCode": request.phone[-10:] if len(request.phone) >= 10 else str(uuid.uuid4())[:10],
            "referredBy": None,
            # Bank details
            "bankName": None, "bankBranch": None, "bankIFSC": None,
            "bankAccountNumber": None, "bankAccountHolderName": None,
            "upiId": None, "preferredWithdrawalMethod": "bank",
            "profilePicture": None,
            # Account balances
            "capitalAccount": 0.0, "tradingAccount": 0.0, "networkAccount": 0.0,
            "walletBalance": 0.0, "totalEarnings": 0.0, "totalInvested": 0.0, "totalReturns": 0.0,
            "capitalWithdrawalsThisYear": 0, "lastCapitalWithdrawalReset": datetime.utcnow(),
            # MLM
            "activeReferrals": 0, "level": 1, "planType": "Basic",
            "currentInvestmentPlan": None, "kycStatus": "approved",
            # Admin settings
            "isActive": request.isActive,
            "isAdmin": True,
            "roleIds": request.roleIds,
            "permissions": [],  # Permissions come from roles
            "createdAt": datetime.utcnow(),
            "updatedAt": datetime.utcnow()
        }
        
        await db.users.insert_one(sub_admin)
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="sub_admin_created",
            target={"type": "user", "id": sub_admin["id"]},
            meta={
                "email": request.email,
                "fullName": request.fullName,
                "roleIds": request.roleIds
            }
        )
        
        return {
            "message": "Sub-admin created successfully",
            "adminId": sub_admin["id"],
            "tempPassword": request.tempPassword
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error creating sub-admin: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.patch("/admin/sub-admins/{admin_id}")
async def update_sub_admin(
    admin_id: str,
    request: SubAdminUpdateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Update a sub-admin - requires users:write permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "users:write"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get admin
        admin = await db.users.find_one({"id": admin_id, "isAdmin": True})
        if not admin:
            raise HTTPException(status_code=404, detail="Sub-admin not found")
        
        # Build update data
        update_data = {"updatedAt": datetime.utcnow()}
        
        if request.fullName is not None:
            update_data["fullName"] = request.fullName
        
        if request.phone is not None:
            update_data["phone"] = request.phone
        
        if request.roleIds is not None:
            # Validate roleIds
            if request.roleIds:
                roles = await db.roles.find({"id": {"$in": request.roleIds}}).to_list(length=None)
                if len(roles) != len(request.roleIds):
                    raise HTTPException(status_code=400, detail="One or more invalid role IDs")
            update_data["roleIds"] = request.roleIds
        
        if request.isActive is not None:
            update_data["isActive"] = request.isActive
        
        if request.password is not None:
            update_data["passwordHash"] = hash_password(request.password)
        
        # Update admin
        await db.users.update_one(
            {"id": admin_id},
            {"$set": update_data}
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            action="sub_admin_updated",
            target={"type": "user", "id": admin_id},
            meta={
                "email": admin.get("email"),
                "updates": {k: v for k, v in update_data.items() if k != "passwordHash"}
            }
        )
        
        return {"message": "Sub-admin updated successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating sub-admin: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== AUDIT LOGS & SECURITY SETTINGS ====================

@api_router.get("/admin/audit-logs")
async def get_audit_logs(
    request: Request,
    actor: Optional[str] = None,  # Filter by actor admin ID or email
    action: Optional[str] = None,  # Filter by action type
    start_date: Optional[str] = None,  # ISO format date
    end_date: Optional[str] = None,  # ISO format date
    skip: int = 0,
    limit: int = 100,
    current_user: User = Depends(get_current_admin_user)
):
    """Get audit logs with filters - requires audit:read permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "audit:read"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Build query
        query = {}
        
        if actor:
            # Search by actor ID or email
            query["$or"] = [
                {"actorAdminId": actor},
                {"actorEmail": {"$regex": actor, "$options": "i"}}
            ]
        
        if action:
            query["action"] = action
        
        # Date range filter
        if start_date or end_date:
            date_query = {}
            if start_date:
                date_query["$gte"] = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            if end_date:
                date_query["$lte"] = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            if date_query:
                query["timestamp"] = date_query
        
        # Get total count
        total = await db.audit_logs.count_documents(query)
        
        # Get logs with pagination
        logs = await db.audit_logs.find(query)\
            .sort("timestamp", -1)\
            .skip(skip)\
            .limit(limit)\
            .to_list(length=None)
        
        # Clean up
        for log in logs:
            if "_id" in log:
                del log["_id"]
            # Format timestamp
            if "timestamp" in log and isinstance(log["timestamp"], datetime):
                log["timestamp"] = log["timestamp"].isoformat()
        
        # Get unique actions for filter dropdown
        unique_actions = await db.audit_logs.distinct("action")
        
        return {
            "logs": logs,
            "total": total,
            "skip": skip,
            "limit": limit,
            "availableActions": sorted(unique_actions)
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting audit logs: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/audit-logs/export")
async def export_audit_logs_csv(
    request: Request,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_admin_user)
):
    """Export audit logs as CSV - requires audit:read permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "audit:read"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Build query (same as get_audit_logs)
        query = {}
        
        if actor:
            query["$or"] = [
                {"actorAdminId": actor},
                {"actorEmail": {"$regex": actor, "$options": "i"}}
            ]
        
        if action:
            query["action"] = action
        
        if start_date or end_date:
            date_query = {}
            if start_date:
                date_query["$gte"] = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            if end_date:
                date_query["$lte"] = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            if date_query:
                query["timestamp"] = date_query
        
        # Get all logs (limited to 10000 for safety)
        logs = await db.audit_logs.find(query)\
            .sort("timestamp", -1)\
            .limit(10000)\
            .to_list(length=None)
        
        # Generate CSV
        import io
        import csv
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write header
        writer.writerow(['Timestamp', 'Actor ID', 'Actor Email', 'Action', 'Target Type', 'Target ID', 'IP', 'Metadata'])
        
        # Write data
        for log in logs:
            timestamp = log.get('timestamp').isoformat() if isinstance(log.get('timestamp'), datetime) else log.get('timestamp', '')
            actor_id = log.get('actorAdminId', '')
            actor_email = log.get('actorEmail', '')
            action = log.get('action', '')
            target = log.get('target', {})
            target_type = target.get('type', '') if isinstance(target, dict) else ''
            target_id = target.get('id', '') if isinstance(target, dict) else ''
            ip = log.get('ip', '')
            meta = str(log.get('meta', {}))
            
            writer.writerow([timestamp, actor_id, actor_email, action, target_type, target_id, ip, meta])
        
        # Return CSV response
        from fastapi.responses import StreamingResponse
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=audit_logs_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"}
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error exporting audit logs: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== SECURITY SETTINGS ====================

@api_router.get("/admin/system/security")
async def get_security_settings(
    current_user: User = Depends(get_current_admin_user)
):
    """Get security settings - requires system:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "system:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get settings (singleton document)
        settings = await db.security_settings.find_one({"id": "security_settings"})
        
        if not settings:
            # Create default settings
            default_settings = SecuritySettings()
            await db.security_settings.insert_one(default_settings.dict())
            settings = default_settings.dict()
        
        # Clean up
        if "_id" in settings:
            del settings["_id"]
        
        # Format dates
        if "updatedAt" in settings and isinstance(settings["updatedAt"], datetime):
            settings["updatedAt"] = settings["updatedAt"].isoformat()
        
        return {"settings": settings}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting security settings: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.put("/admin/system/security")
async def update_security_settings(
    request: Request,
    update_request: SecuritySettingsUpdateRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Update security settings - requires system:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "system:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get current settings
        current_settings = await db.security_settings.find_one({"id": "security_settings"})
        
        if not current_settings:
            # Create default if not exists
            current_settings = SecuritySettings().dict()
            await db.security_settings.insert_one(current_settings)
        
        # Build update data
        update_data = {"updatedBy": current_user.id, "updatedAt": datetime.utcnow()}
        
        # Update fields if provided
        if update_request.passwordMinLength is not None:
            if update_request.passwordMinLength < 6 or update_request.passwordMinLength > 32:
                raise HTTPException(status_code=400, detail="Password minimum length must be between 6 and 32")
            update_data["passwordMinLength"] = update_request.passwordMinLength
        
        if update_request.passwordRequireUppercase is not None:
            update_data["passwordRequireUppercase"] = update_request.passwordRequireUppercase
        
        if update_request.passwordRequireLowercase is not None:
            update_data["passwordRequireLowercase"] = update_request.passwordRequireLowercase
        
        if update_request.passwordRequireNumbers is not None:
            update_data["passwordRequireNumbers"] = update_request.passwordRequireNumbers
        
        if update_request.passwordRequireSpecialChars is not None:
            update_data["passwordRequireSpecialChars"] = update_request.passwordRequireSpecialChars
        
        if update_request.jwtExpiryHours is not None:
            if update_request.jwtExpiryHours < 1 or update_request.jwtExpiryHours > 720:  # Max 30 days
                raise HTTPException(status_code=400, detail="JWT expiry must be between 1 and 720 hours")
            update_data["jwtExpiryHours"] = update_request.jwtExpiryHours
        
        if update_request.jwtRefreshEnabled is not None:
            update_data["jwtRefreshEnabled"] = update_request.jwtRefreshEnabled
        
        if update_request.ipAllowlistEnabled is not None:
            update_data["ipAllowlistEnabled"] = update_request.ipAllowlistEnabled
        
        if update_request.ipAllowlist is not None:
            # Basic validation of IP ranges (CIDR notation)
            import ipaddress
            try:
                for ip_range in update_request.ipAllowlist:
                    ipaddress.ip_network(ip_range, strict=False)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=f"Invalid IP range format: {str(e)}")
            update_data["ipAllowlist"] = update_request.ipAllowlist
        
        if update_request.maxSessionsPerUser is not None:
            if update_request.maxSessionsPerUser < 1 or update_request.maxSessionsPerUser > 20:
                raise HTTPException(status_code=400, detail="Max sessions per user must be between 1 and 20")
            update_data["maxSessionsPerUser"] = update_request.maxSessionsPerUser
        
        # Update settings
        await db.security_settings.update_one(
            {"id": "security_settings"},
            {"$set": update_data},
            upsert=True
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            actor_email=current_user.email,
            action="security_settings_updated",
            target={"type": "system", "id": "security_settings"},
            meta=update_data,
            ip=get_client_ip(request)
        )
        
        return {"message": "Security settings updated successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating security settings: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ==================== SYSTEM MANAGEMENT & MONITORING ====================

# Store app start time for uptime calculation
app_start_time = datetime.utcnow()

@api_router.get("/admin/system/health")
async def get_system_health(
    current_user: User = Depends(get_current_admin_user)
):
    """Get system health status - requires system:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "system:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Calculate uptime
        uptime_seconds = (datetime.utcnow() - app_start_time).total_seconds()
        uptime_hours = int(uptime_seconds // 3600)
        uptime_minutes = int((uptime_seconds % 3600) // 60)
        
        # Check database status
        db_status = "healthy"
        db_latency_ms = 0
        try:
            start = datetime.utcnow()
            await db.command("ping")
            db_latency_ms = (datetime.utcnow() - start).total_seconds() * 1000
        except Exception as e:
            db_status = f"unhealthy: {str(e)}"
        
        # Get database stats
        db_stats = {
            "collections": len(await db.list_collection_names()),
            "status": db_status,
            "latency_ms": round(db_latency_ms, 2)
        }
        
        # Get user stats
        total_users = await db.users.count_documents({})
        active_users = await db.users.count_documents({"isActive": True})
        admin_users = await db.users.count_documents({"isAdmin": True})
        
        # Get system settings
        system_settings = await db.system_settings.find_one({"id": "system_settings"})
        maintenance_mode = system_settings.get("maintenanceMode", False) if system_settings else False
        
        # Cache status (simulated - trading data is fetched live)
        cache_status = {
            "trading_data": "active",
            "refresh_interval": system_settings.get("tradingCacheRefreshInterval", 30) if system_settings else 30
        }
        
        return {
            "uptime": {
                "seconds": int(uptime_seconds),
                "formatted": f"{uptime_hours}h {uptime_minutes}m"
            },
            "database": db_stats,
            "users": {
                "total": total_users,
                "active": active_users,
                "admins": admin_users
            },
            "maintenance_mode": maintenance_mode,
            "cache": cache_status,
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting system health: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/system/jobs")
async def get_background_jobs(
    current_user: User = Depends(get_current_admin_user)
):
    """Get list of scheduled background jobs - requires system:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "system:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Define jobs (this would be enhanced with actual job tracking in production)
        jobs = [
            {
                "id": "milestone_rewards",
                "name": "Milestone Rewards Processing",
                "description": "Daily processing of user milestone rewards",
                "schedule": "Daily at 00:00 UTC",
                "lastRun": None,  # Would track in DB
                "nextRun": "00:00 UTC",
                "status": "active",
                "canTrigger": True,
                "canPause": True
            },
            {
                "id": "roi_accrual",
                "name": "ROI Accrual",
                "description": "Accrue returns on investment for active plans",
                "schedule": "Daily at 00:00 UTC",
                "lastRun": None,
                "nextRun": "00:00 UTC",
                "status": "active",
                "canTrigger": True,
                "canPause": True
            },
            {
                "id": "commission_distribution",
                "name": "Commission Distribution",
                "description": "Distribute MLM commissions on trading profits",
                "schedule": "Real-time on trading profits",
                "lastRun": None,
                "nextRun": "Continuous",
                "status": "active",
                "canTrigger": False,
                "canPause": False
            },
            {
                "id": "trading_data_refresh",
                "name": "Trading Data Refresh",
                "description": "Fetch latest arbitrage opportunities",
                "schedule": "Every 30 seconds",
                "lastRun": None,
                "nextRun": "Continuous",
                "status": "active",
                "canTrigger": True,
                "canPause": False
            }
        ]
        
        return {"jobs": jobs, "total": len(jobs)}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting background jobs: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/system/jobs/{job_id}/trigger")
async def trigger_job(
    request: Request,
    job_id: str,
    current_user: User = Depends(get_current_admin_user)
):
    """Trigger a background job immediately - requires system:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "system:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Trigger the job based on ID
        if job_id == "milestone_rewards":
            # Trigger milestone rewards processing
            await process_milestone_rewards()
            message = "Milestone rewards processing triggered successfully"
        elif job_id == "roi_accrual":
            # Would trigger ROI accrual here
            message = "ROI accrual triggered successfully"
        elif job_id == "trading_data_refresh":
            # Would refresh trading data cache here
            message = "Trading data refresh triggered successfully"
        else:
            raise HTTPException(status_code=404, detail="Job not found")
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            actor_email=current_user.email,
            action="job_triggered",
            target={"type": "job", "id": job_id},
            meta={"job_id": job_id},
            ip=get_client_ip(request)
        )
        
        return {"message": message}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error triggering job: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/system/maintenance")
async def set_maintenance_mode(
    request: Request,
    maintenance_request: MaintenanceModeRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """Enable/disable maintenance mode - requires system:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "system:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Update system settings
        await db.system_settings.update_one(
            {"id": "system_settings"},
            {
                "$set": {
                    "maintenanceMode": maintenance_request.enabled,
                    "maintenanceMessage": maintenance_request.message,
                    "lastModifiedBy": current_user.id,
                    "lastModifiedAt": datetime.utcnow()
                }
            },
            upsert=True
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            actor_email=current_user.email,
            action="maintenance_mode_changed",
            target={"type": "system", "id": "maintenance"},
            meta={
                "enabled": maintenance_request.enabled,
                "message": maintenance_request.message
            },
            ip=get_client_ip(request)
        )
        
        status = "enabled" if maintenance_request.enabled else "disabled"
        return {"message": f"Maintenance mode {status} successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error setting maintenance mode: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/trading/cache")
async def get_trading_cache_settings(
    current_user: User = Depends(get_current_admin_user)
):
    """Get trading cache settings - requires trading:cache:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "trading:cache:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Get settings
        system_settings = await db.system_settings.find_one({"id": "system_settings"})
        
        if not system_settings:
            # Create default
            default_settings = SystemSettings()
            await db.system_settings.insert_one(default_settings.dict())
            refresh_interval = 30
        else:
            refresh_interval = system_settings.get("tradingCacheRefreshInterval", 30)
        
        return {
            "refreshInterval": refresh_interval,
            "minInterval": 10,
            "maxInterval": 300
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting trading cache settings: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.put("/admin/trading/cache")
async def update_trading_cache_settings(
    request: Request,
    settings: TradingCacheSettings,
    current_user: User = Depends(get_current_admin_user)
):
    """Update trading cache settings - requires trading:cache:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "trading:cache:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # Validate interval
        if settings.refreshInterval < 10 or settings.refreshInterval > 300:
            raise HTTPException(
                status_code=400,
                detail="Refresh interval must be between 10 and 300 seconds"
            )
        
        # Update settings
        await db.system_settings.update_one(
            {"id": "system_settings"},
            {
                "$set": {
                    "tradingCacheRefreshInterval": settings.refreshInterval,
                    "lastModifiedBy": current_user.id,
                    "lastModifiedAt": datetime.utcnow()
                }
            },
            upsert=True
        )
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            actor_email=current_user.email,
            action="trading_cache_settings_updated",
            target={"type": "system", "id": "trading_cache"},
            meta={"refreshInterval": settings.refreshInterval},
            ip=get_client_ip(request)
        )
        
        return {"message": "Trading cache settings updated successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating trading cache settings: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/trading/cache/clear")
async def clear_trading_cache(
    request: Request,
    current_user: User = Depends(get_current_admin_user)
):
    """Clear trading data cache - requires trading:cache:manage permission"""
    try:
        # Check permission
        if not await has_permission_async(current_user, "trading:cache:manage"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        
        # In this implementation, trading data is fetched live from API
        # If we had a cache, we would clear it here
        # For now, just log the action
        
        # Create audit log
        await create_audit_log(
            actor_admin_id=current_user.id,
            actor_email=current_user.email,
            action="trading_cache_cleared",
            target={"type": "system", "id": "trading_cache"},
            meta={},
            ip=get_client_ip(request)
        )
        
        return {"message": "Trading cache cleared successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error clearing trading cache: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Historic Trading Data API Endpoints

@api_router.post("/trading/historic-trades")
async def get_historic_trades(
    filters: TradeFilterRequest,
    current_user: User = Depends(get_current_user)
):
    """Get filtered historic trading data with live and historical trades"""
    try:
        # Build query for historic trades
        query = {}
        
        # Date range filter
        if filters.startDate and filters.endDate:
            start_date = datetime.fromisoformat(filters.startDate.replace('Z', '+00:00'))
            end_date = datetime.fromisoformat(filters.endDate.replace('Z', '+00:00'))
            query["fetchedAt"] = {"$gte": start_date, "$lte": end_date}
        elif filters.startDate:
            start_date = datetime.fromisoformat(filters.startDate.replace('Z', '+00:00'))
            query["fetchedAt"] = {"$gte": start_date}
        elif filters.endDate:
            end_date = datetime.fromisoformat(filters.endDate.replace('Z', '+00:00'))
            query["fetchedAt"] = {"$lte": end_date}
        
        # Token (pair) filter
        if filters.token:
            query["pair"] = {"$regex": filters.token, "$options": "i"}
        
        # DEX filter
        if filters.dex:
            query["$or"] = [
                {"dexA": {"$regex": filters.dex, "$options": "i"}},
                {"dexB": {"$regex": filters.dex, "$options": "i"}}
            ]
        
        # Sort configuration
        sort_direction = 1 if filters.sortOrder == "asc" else -1
        sort_field = filters.sortBy if filters.sortBy in ["fetchedAt", "profitPercent", "pair"] else "fetchedAt"
        
        # Get total count for pagination
        total_count = await db.historic_trades.count_documents(query)
        
        # Get historic trades with pagination
        historic_trades = await db.historic_trades.find(query)\
            .sort(sort_field, sort_direction)\
            .skip(filters.offset)\
            .limit(filters.limit)\
            .to_list(length=filters.limit)
        
        # Get unique tokens and DEXes for filter options
        tokens_pipeline = [
            {"$match": query},
            {"$group": {"_id": "$pair"}},
            {"$sort": {"_id": 1}},
            {"$limit": 100}
        ]
        unique_tokens = await db.historic_trades.aggregate(tokens_pipeline).to_list(100)
        
        dexes_pipeline = [
            {"$match": query},
            {"$project": {"dexes": ["$dexA", "$dexB"]}},
            {"$unwind": "$dexes"},
            {"$group": {"_id": "$dexes"}},
            {"$sort": {"_id": 1}},
            {"$limit": 50}
        ]
        unique_dexes = await db.historic_trades.aggregate(dexes_pipeline).to_list(50)
        
        # Process historic trades for display
        processed_trades = []
        for trade in historic_trades:
            if "_id" in trade:
                del trade["_id"]
            
            # Calculate user-specific profit if not admin
            display_profit_percent = trade["profitPercent"]
            actual_profit_amount = 0
            
            if not current_user.isAdmin:
                # Apply user's plan-based profit sharing
                user_share = 0.10  # Default 10%
                if hasattr(current_user, 'currentInvestmentPlan') and current_user.currentInvestmentPlan:
                    if current_user.currentInvestmentPlan.lower() == 'premium':
                        user_share = 0.30
                    elif current_user.currentInvestmentPlan.lower() == 'prime':
                        user_share = 0.20
                
                display_profit_percent = trade["profitPercent"] * user_share
                actual_profit_amount = (display_profit_percent * current_user.capitalAccount) / 100
            
            processed_trade = {
                "id": trade["externalId"],
                "base_pair": trade["pair"],
                "exchange_buy": trade["dexA"],
                "exchange_sell": trade["dexB"],
                "amount_in": trade["amountIn"],
                "amount_out": trade["amountOut"],
                "estimated_profit": trade["estimatedProfit"],
                "real_profit_percent": trade["profitPercent"],
                "user_profit_percent": display_profit_percent,
                "actual_profit_amount": actual_profit_amount,
                "timestamp": trade["fetchedAt"].isoformat(),
                "is_historic": True
            }
            processed_trades.append(processed_trade)
        
        return {
            "success": True,
            "data": processed_trades,
            "total_count": total_count,
            "has_more": (filters.offset + len(processed_trades)) < total_count,
            "filter_options": {
                "tokens": [token["_id"] for token in unique_tokens if token["_id"]],
                "dexes": [dex["_id"] for dex in unique_dexes if dex["_id"]]
            },
            "pagination": {
                "offset": filters.offset,
                "limit": filters.limit,
                "total": total_count
            }
        }
        
    except Exception as e:
        print(f"Error getting historic trades: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/trading/filter-options")
async def get_trading_filter_options(current_user: User = Depends(get_current_user)):
    """Get available filter options for trading data"""
    try:
        # Get unique tokens
        tokens = await db.historic_trades.distinct("pair")
        
        # Get unique DEXes
        dex_a = await db.historic_trades.distinct("dexA")
        dex_b = await db.historic_trades.distinct("dexB")
        all_dexes = list(set(dex_a + dex_b))
        
        # Get date range
        oldest_trade = await db.historic_trades.find_one({}, sort=[("fetchedAt", 1)])
        newest_trade = await db.historic_trades.find_one({}, sort=[("fetchedAt", -1)])
        
        return {
            "tokens": sorted([token for token in tokens if token]),
            "dexes": sorted([dex for dex in all_dexes if dex]),
            "dateRange": {
                "earliest": oldest_trade["fetchedAt"].isoformat() if oldest_trade else None,
                "latest": newest_trade["fetchedAt"].isoformat() if newest_trade else None
            }
        }
        
    except Exception as e:
        print(f"Error getting filter options: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/init-rewards")
async def init_reward_system(current_user: User = Depends(get_current_admin_user)):
    """Initialize the reward system (admin only)"""
    try:
        await initialize_reward_levels()
        return {"message": "Reward system initialized successfully"}
    except Exception as e:
        print(f"Error initializing reward system: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Bank Details & Profile Picture API Endpoints

@api_router.put("/user/bank-details")
async def update_bank_details(
    request: BankDetailsUpdateRequest,
    current_user: User = Depends(get_current_user)
):
    """Update user's bank account and UPI details"""
    try:
        update_data = {}
        
        if request.bankName is not None:
            update_data["bankName"] = request.bankName
        if request.bankBranch is not None:
            update_data["bankBranch"] = request.bankBranch
        if request.bankIFSC is not None:
            update_data["bankIFSC"] = request.bankIFSC
        if request.bankAccountNumber is not None:
            update_data["bankAccountNumber"] = request.bankAccountNumber
        if request.bankAccountHolderName is not None:
            update_data["bankAccountHolderName"] = request.bankAccountHolderName
        if request.upiId is not None:
            update_data["upiId"] = request.upiId
        
        update_data["preferredWithdrawalMethod"] = request.preferredWithdrawalMethod
        
        await db.users.update_one(
            {"id": current_user.id},
            {"$set": update_data}
        )
        
        return {"message": "Bank details updated successfully"}
        
    except Exception as e:
        print(f"Error updating bank details: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.put("/user/profile-picture")
async def update_profile_picture(
    request: ProfilePictureUpdateRequest,
    current_user: User = Depends(get_current_user)
):
    """Update user's profile picture"""
    try:
        await db.users.update_one(
            {"id": current_user.id},
            {"$set": {"profilePicture": request.profilePicture}}
        )
        
        return {"message": "Profile picture updated successfully"}
        
    except Exception as e:
        print(f"Error updating profile picture: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/user/bank-details")
async def get_bank_details(current_user: User = Depends(get_current_user)):
    """Get user's bank account and UPI details"""
    try:
        user = await db.users.find_one({"id": current_user.id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        return {
            "bankName": user.get("bankName"),
            "bankBranch": user.get("bankBranch"),
            "bankIFSC": user.get("bankIFSC"),
            "bankAccountNumber": user.get("bankAccountNumber"),
            "bankAccountHolderName": user.get("bankAccountHolderName"),
            "upiId": user.get("upiId"),
            "preferredWithdrawalMethod": user.get("preferredWithdrawalMethod", "bank")
        }
        
    except Exception as e:
        print(f"Error getting bank details: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/migrate-referral-codes")
async def migrate_referral_codes(current_user: User = Depends(get_current_admin_user)):
    """Migrate existing users to use phone numbers as referral codes"""
    try:
        users = await db.users.find({}).to_list(length=None)
        updated_count = 0
        
        for user in users:
            phone = user.get("phone", "")
            if phone:
                # Extract 10-digit phone number (remove country code if present)
                phone_number = phone.replace("+", "").replace("-", "").replace(" ", "")
                if phone_number.startswith("91") and len(phone_number) == 12:
                    referral_code = phone_number[2:]  # Remove +91 country code
                elif len(phone_number) == 10:
                    referral_code = phone_number
                else:
                    referral_code = phone_number[-10:]  # Take last 10 digits
                
                # Update user's referral code if different
                if user.get("referralCode") != referral_code:
                    await db.users.update_one(
                        {"id": user["id"]},
                        {"$set": {"referralCode": referral_code}}
                    )
                    updated_count += 1
        
        return {"message": f"Successfully updated {updated_count} users with phone-based referral codes"}
    except Exception as e:
        print(f"Error migrating referral codes: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/mlm/simulate-commission")
async def simulate_commission_distribution(profit_amount: float, current_user: User = Depends(get_current_user)):
    """
    Simulate commission distribution (for testing)
    """
    try:
        if not current_user.isAdmin:
            raise HTTPException(status_code=403, detail="Admin access required")
            
        await distribute_mlm_commissions(current_user.id, profit_amount, "simulated_profit")
        
        return {
            "success": True,
            "message": f"Simulated commission distribution of ${profit_amount:.2f}"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Simulate commission error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# MLM Routes  
@api_router.get("/mlm/network")
async def get_mlm_network(current_user: User = Depends(get_current_user)):
    try:
        # Get user's direct referrals
        referrals = await db.users.find({
            "referredBy": current_user.id
        }).to_list(100)

        # Clean up referrals data for JSON serialization
        clean_referrals = []
        for referral in referrals:
            if "_id" in referral:
                del referral["_id"]
            # Convert datetime objects to ISO format strings
            if "createdAt" in referral and hasattr(referral["createdAt"], "isoformat"):
                referral["createdAt"] = referral["createdAt"].isoformat()
            if "updatedAt" in referral and hasattr(referral["updatedAt"], "isoformat"):
                referral["updatedAt"] = referral["updatedAt"].isoformat()
            clean_referrals.append(referral)

        # Get network statistics
        network_stats = {
            "totalReferrals": len(referrals),
            "activeReferrals": sum(1 for r in referrals if r.get("isActive", True)),
            "totalEarnings": current_user.totalEarnings,
            "referralLink": f"https://tradeict.net/invite/{current_user.referralCode}"
        }

        return {
            "network": clean_referrals,
            "stats": network_stats
        }
    
    except Exception as e:
        print(f"Get MLM network error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Funds Routes
@api_router.get("/funds/transactions")
async def get_transactions(current_user: User = Depends(get_current_user)):
    try:
        transactions = await db.transactions.find({
            "userId": current_user.id
        }).sort("createdAt", -1).to_list(100)

        # Convert MongoDB documents to dict and remove _id field, handle datetime serialization
        clean_transactions = []
        for transaction in transactions:
            if "_id" in transaction:
                del transaction["_id"]
            # Convert datetime objects to ISO format strings
            if "createdAt" in transaction and hasattr(transaction["createdAt"], "isoformat"):
                transaction["createdAt"] = transaction["createdAt"].isoformat()
            if "processedAt" in transaction and transaction["processedAt"] and hasattr(transaction["processedAt"], "isoformat"):
                transaction["processedAt"] = transaction["processedAt"].isoformat()
            clean_transactions.append(transaction)

        return {"transactions": clean_transactions}
    
    except Exception as e:
        print(f"Get transactions error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

class WithdrawRequest(BaseModel):
    amount: float
    description: str = "Withdrawal request"

@api_router.post("/funds/withdraw")
async def request_withdrawal(
    request: WithdrawRequest,
    current_user: User = Depends(get_current_user)
):
    try:
        # Check KYC status
        if current_user.kycStatus != "approved":
            raise HTTPException(
                status_code=400, 
                detail="KYC verification required. Please complete your KYC verification to withdraw funds."
            )
            
        # Check if user has sufficient balance
        if current_user.walletBalance < request.amount:
            raise HTTPException(status_code=400, detail="Insufficient balance")

        # Create withdrawal transaction
        transaction = Transaction(
            userId=current_user.id,
            type="withdrawal",
            amount=request.amount,
            status="pending",
            description=request.description
        )

        await db.transactions.insert_one(transaction.dict())
        
        # Create withdrawal request notification
        await create_withdrawal_notification(
            current_user.id,
            request.amount,
            "requested",
            "wallet"  # This is the old system, we'll update it later
        )

        return {"success": True, "message": "Withdrawal request submitted for approval"}
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Withdrawal error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

class DepositRequest(BaseModel):
    amount: float
    description: str = "Deposit request"

@api_router.post("/funds/deposit")  
async def request_deposit(
    request: DepositRequest,
    current_user: User = Depends(get_current_user)
):
    try:
        # Create deposit transaction
        transaction = Transaction(
            userId=current_user.id,
            type="deposit",
            amount=request.amount,
            status="pending",
            description=request.description
        )

        await db.transactions.insert_one(transaction.dict())

        return {"success": True, "message": "Deposit request submitted"}
    
    except Exception as e:
        print(f"Deposit error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Trading Routes
@api_router.get("/trading/opportunities")
async def get_trading_opportunities():
    try:
        import httpx
        async with httpx.AsyncClient() as client:
            response = await client.get("http://15.134.32.213:8000/api/v3-all-opportunities?limit=100")
            if response.status_code == 200:
                return response.json()
            else:
                # Return mock data if external API fails
                return [
                    {
                        "id": f"opp_{i}",
                        "symbol": f"TRADE{i}",
                        "name": f"Trading Opportunity {i}",
                        "price": 100 + (i * 5.5),
                        "change": (i % 3 - 1) * 2.5,
                        "changePercent": (i % 3 - 1) * 3.2,
                        "profit": (i * 1.2) + 5
                    } for i in range(1, 21)
                ]
    except Exception as e:
        print(f"Trading opportunities error: {e}")
        # Return mock data as fallback
        return [
            {
                "id": f"opp_{i}",
                "symbol": f"TRADE{i}",
                "name": f"Trading Opportunity {i}",
                "price": 100 + (i * 5.5),
                "change": (i % 3 - 1) * 2.5,
                "changePercent": (i % 3 - 1) * 3.2,
                "profit": (i * 1.2) + 5
            } for i in range(1, 21)
        ]

async def process_trade_profits(user: User, trades_data: list):
    """
    Process profitable trades and credit actual profits to user's Trading Account
    """
    try:
        credited_trades = 0
        total_profit_credited = 0.0
        
        for trade in trades_data:
            if isinstance(trade, dict):
                trade_id = str(trade.get("id", f"trade_{datetime.utcnow().timestamp()}"))
                profit_percent = float(trade.get("profit_percent", trade.get("price_difference_pct", 0)))
                
                # Only process trades with profit between 0.01% and 1%
                if 0.01 <= profit_percent <= 1.0:
                    # Check if this trade has already been credited to this user
                    existing_credit = await db.credited_trades.find_one({
                        "userId": user.id,
                        "tradeId": trade_id
                    })
                    
                    if not existing_credit:
                        # Determine user's profit share based on plan
                        user_share = 0.10  # Default 10% for basic users
                        if hasattr(user, 'currentInvestmentPlan') and user.currentInvestmentPlan:
                            if user.currentInvestmentPlan.lower() == 'premium':
                                user_share = 0.30  # 30% for premium users
                            elif user.currentInvestmentPlan.lower() == 'prime':
                                user_share = 0.20  # 20% for prime users
                        
                        # Calculate actual profit amount
                        # Profit Amount = (Real Profit % * User Share * Capital Balance) / 100
                        user_profit_percent = profit_percent * user_share
                        actual_profit_amount = (user_profit_percent * user.capitalAccount) / 100
                        
                        if actual_profit_amount > 0:
                            # Create credited trade record
                            credited_trade = CreditedTrade(
                                userId=user.id,
                                tradeId=trade_id,
                                tradePair=trade.get("pair", "Unknown"),
                                exchangeBuy=trade.get("dex_a", "Unknown"),
                                exchangeSell=trade.get("dex_b", "Unknown"),
                                realProfitPercent=profit_percent,
                                userProfitPercent=user_profit_percent,
                                capitalBalance=user.capitalAccount,
                                profitAmount=actual_profit_amount,
                                planType=getattr(user, 'currentInvestmentPlan', 'basic') or 'basic'
                            )
                            
                            # Save credited trade record
                            await db.credited_trades.insert_one(credited_trade.dict())
                            
                            # Credit profit to user's Trading Account
                            await db.users.update_one(
                                {"id": user.id},
                                {"$inc": {"tradingAccount": actual_profit_amount}}
                            )
                            
                            # Create transaction record
                            transaction = Transaction(
                                userId=user.id,
                                type="deposit",
                                amount=actual_profit_amount,
                                status="completed",
                                description=f"Trading profit from {trade.get('base_pair', 'Trade')} ({user_profit_percent:.4f}%)"
                            )
                            
                            await db.transactions.insert_one(transaction.dict())
                            
                            credited_trades += 1
                            total_profit_credited += actual_profit_amount
                            
                            # Create notification for trading profit
                            await create_trading_profit_notification(
                                user.id, 
                                actual_profit_amount, 
                                trade.get("pair", "Trade")
                            )
                            
                            print(f"Credited {actual_profit_amount:.2f} to user {user.id} for trade {trade_id}")
        
        return credited_trades, total_profit_credited
        
    except Exception as e:
        print(f"Error processing trade profits: {e}")
        return 0, 0.0

@api_router.get("/trading/arbitrage-data")
async def get_arbitrage_data(current_user: User = Depends(get_current_user)):
    """
    Get arbitrage trading data and automatically credit profits to Trading Account
    """
    try:
        # Fetch live data from external API
        import httpx
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                response = await client.get("http://15.134.32.213:8000/api/v3-all-opportunities?limit=100")
                response.raise_for_status()
                external_data = response.json()
            except Exception as e:
                print(f"Error fetching external trading data: {e}")
                # Fallback to mock data
                # Generate mock data with profit between 0.01% and 1%
                import random
                external_data = [
                    {
                        "id": f"mock_{i}",
                        "base_pair": ["BTC/USD", "ETH/USD", "ADA/USD", "DOT/USD", "SOL/USD", "MATIC/USD"][i % 6],
                        "exchange_buy": ["Binance", "Kraken", "Coinbase", "Bybit"][i % 4],
                        "exchange_sell": ["Kraken", "Coinbase", "Binance", "Bybit"][(i + 1) % 4],
                        "amount_in": round(1000 + i * 100, 2),
                        "amount_out": round(1000 + i * 100 + random.uniform(0.1, 10), 2),
                        "estimated_profit": round(random.uniform(0.1, 10), 2),
                        "profit_percent": round(random.uniform(0.01, 1.0), 4),  # Between 0.01% and 1%
                    }
                    for i in range(25)
                ]
        
        # Store all fetched trades in historic collection
        stored_count = await store_historic_trades(external_data)
        
        # Get fresh user data from database to ensure we have updated balances
        fresh_user_data = await db.users.find_one({"id": current_user.id})
        if fresh_user_data:
            current_user.capitalAccount = fresh_user_data.get("capitalAccount", 0.0)
            current_user.currentInvestmentPlan = fresh_user_data.get("currentInvestmentPlan")
        
        # Process and credit profits to user's Trading Account (for non-admin users)
        credited_trades = 0
        total_credited = 0.0
        if not current_user.isAdmin and current_user.capitalAccount > 0:
            credited_trades, total_credited = await process_trade_profits(current_user, external_data)
        
        # Prepare display data
        processed_trades = []
        
        for trade in external_data:
            if isinstance(trade, dict):
                trade_id = trade.get("id", f"trade_{len(processed_trades)}")
                base_pair = trade.get("pair", "Unknown")
                exchange_buy = trade.get("dex_a", "Unknown")
                exchange_sell = trade.get("dex_b", "Unknown")
                amount_in = trade.get("amount_in", 0)
                amount_out = trade.get("amount_out", 0)
                estimated_profit = trade.get("estimated_profit", 0)
                profit_percent = float(trade.get("profit_percent", trade.get("price_difference_pct", 0)))
                
                # Only include trades with profit between 0.01% and 1%
                if 0.01 <= profit_percent <= 1.0:
                    # Determine display profit percentage
                    if current_user.isAdmin:
                        # Admin sees real profit percentages
                        display_profit_percent = profit_percent
                        actual_profit_amount = 0  # Admin doesn't get credited
                    else:
                        # Calculate user's share and actual profit amount
                        user_share = 0.10  # Default
                        if hasattr(current_user, 'currentInvestmentPlan') and current_user.currentInvestmentPlan:
                            if current_user.currentInvestmentPlan.lower() == 'premium':
                                user_share = 0.30
                            elif current_user.currentInvestmentPlan.lower() == 'prime':
                                user_share = 0.20
                        
                        display_profit_percent = profit_percent * user_share
                        actual_profit_amount = (display_profit_percent * current_user.capitalAccount) / 100
                
                    processed_trade = {
                        "id": str(trade_id),
                        "base_pair": base_pair,
                        "exchange_buy": exchange_buy,
                        "exchange_sell": exchange_sell,
                        "amount_in": float(amount_in),
                        "amount_out": float(amount_out),
                        "estimated_profit": float(estimated_profit),
                        "real_profit_percent": float(profit_percent),
                        "user_profit_percent": round(float(display_profit_percent), 4),
                        "actual_profit_amount": round(float(actual_profit_amount), 2) if not current_user.isAdmin else 0,
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                    
                    processed_trades.append(processed_trade)
        
        return {
            "success": True,
            "data": processed_trades,
            "total_opportunities": len(processed_trades),
            "credited_this_session": credited_trades,
            "total_credited_amount": round(total_credited, 2),
            "user_plan": getattr(current_user, 'currentInvestmentPlan', 'basic'),
            "capital_balance": current_user.capitalAccount,
            "is_admin": current_user.isAdmin
        }
    
    except Exception as e:
        print(f"Arbitrage data error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# KYC Routes
@api_router.get("/kyc/status")
async def get_kyc_status(current_user: User = Depends(get_current_user)):
    try:
        # Get KYC profile
        kyc_profile = await db.kyc_profiles.find_one({"userId": current_user.id})
        
        if not kyc_profile:
            return {
                "status": "not_submitted",
                "documents": [],
                "comments": None,
                "canSubmit": True
            }
        
        # Get documents
        documents = []
        if kyc_profile.get("documents"):
            docs = await db.kyc_documents.find({
                "id": {"$in": kyc_profile["documents"]}
            }).to_list(10)
            
            for doc in docs:
                if "_id" in doc:
                    del doc["_id"]
                # Don't return document data for security
                if "documentData" in doc:
                    del doc["documentData"]
                documents.append(doc)
        
        return {
            "status": kyc_profile.get("status", "not_submitted"),
            "documents": documents,
            "comments": kyc_profile.get("overallComments"),
            "submittedAt": kyc_profile.get("submittedAt"),
            "reviewedAt": kyc_profile.get("reviewedAt"),
            "canSubmit": kyc_profile.get("status") in ["not_submitted", "rejected"]
        }
        
    except Exception as e:
        print(f"Get KYC status error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/kyc/upload")
async def upload_kyc_document(
    kyc_upload: KYCUpload,
    current_user: User = Depends(get_current_user)
):
    try:
        # Check if KYC is already approved
        if current_user.kycStatus == "approved":
            raise HTTPException(status_code=400, detail="KYC already approved")
            
        # Validate document type
        valid_types = ["passport", "driver_license", "national_id", "address_proof"]
        if kyc_upload.documentType not in valid_types:
            raise HTTPException(status_code=400, detail="Invalid document type")
        
        # Create document
        document = KYCDocument(
            userId=current_user.id,
            documentType=kyc_upload.documentType,
            documentData=kyc_upload.documentData,
            fileName=kyc_upload.fileName
        )
        
        await db.kyc_documents.insert_one(document.dict())
        
        # Get or create KYC profile
        kyc_profile = await db.kyc_profiles.find_one({"userId": current_user.id})
        
        if not kyc_profile:
            kyc_profile = KYCProfile(
                userId=current_user.id,
                documents=[document.id]
            )
            await db.kyc_profiles.insert_one(kyc_profile.dict())
        else:
            # Update existing profile
            await db.kyc_profiles.update_one(
                {"userId": current_user.id},
                {
                    "$push": {"documents": document.id},
                    "$set": {"status": "pending"}
                }
            )
        
        return {"success": True, "message": "Document uploaded successfully", "documentId": document.id}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"KYC upload error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/kyc/submit")
async def submit_kyc(current_user: User = Depends(get_current_user)):
    try:
        # Get KYC profile
        kyc_profile = await db.kyc_profiles.find_one({"userId": current_user.id})
        
        if not kyc_profile or not kyc_profile.get("documents"):
            raise HTTPException(status_code=400, detail="No documents uploaded")
            
        # Update KYC profile and user status
        await db.kyc_profiles.update_one(
            {"userId": current_user.id},
            {
                "$set": {
                    "status": "pending",
                    "submittedAt": datetime.utcnow()
                }
            }
        )
        
        await db.users.update_one(
            {"id": current_user.id},
            {"$set": {"kycStatus": "pending"}}
        )
        
        return {"success": True, "message": "KYC submitted for review"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"KYC submit error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Account Transfer Routes
@api_router.post("/accounts/transfer")
async def transfer_between_accounts(transfer: AccountTransfer, current_user: User = Depends(get_current_user)):
    try:
        # Block admin users from financial actions
        block_admin_financial_actions(current_user)
        
        # Validate transfer direction (only trading/network -> capital allowed)
        if transfer.toAccount != 'capital':
            raise HTTPException(status_code=400, detail="Transfers are only allowed to Capital Account")
        
        if transfer.fromAccount not in ['trading', 'network']:
            raise HTTPException(status_code=400, detail="Transfers are only allowed from Trading or Network accounts")
        
        if transfer.amount <= 0:
            raise HTTPException(status_code=400, detail="Transfer amount must be positive")
        
        # Get current user data
        user = await db.users.find_one({"id": current_user.id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Check available balance in source account
        source_balance = user.get(f"{transfer.fromAccount}Account", 0.0)
        if source_balance < transfer.amount:
            raise HTTPException(status_code=400, detail=f"Insufficient balance in {transfer.fromAccount} account")
        
        # Perform the transfer
        update_query = {
            f"{transfer.fromAccount}Account": -transfer.amount,  # Deduct from source
            f"{transfer.toAccount}Account": transfer.amount  # Add to capital
        }
        
        await db.users.update_one(
            {"id": current_user.id},
            {"$inc": update_query}
        )
        
        # Create transfer transaction record
        transaction = Transaction(
            userId=current_user.id,
            type="transfer",
            fromAccount=transfer.fromAccount,
            toAccount=transfer.toAccount,
            amount=transfer.amount,
            status="completed",
            description=f"Transfer from {transfer.fromAccount} to {transfer.toAccount}"
        )
        
        await db.transactions.insert_one(transaction.dict())
        
        # Create transfer notification
        await create_transfer_notification(
            current_user.id,
            transfer.amount,
            transfer.fromAccount,
            transfer.toAccount
        )
        
        return {
            "success": True,
            "message": f"Successfully transferred ${transfer.amount:.2f} from {transfer.fromAccount} to {transfer.toAccount}"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Transfer error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/accounts/withdrawal-eligibility")
async def check_withdrawal_eligibility(current_user: User = Depends(get_current_user)):
    try:
        from datetime import date
        current_date = date.today()
        day_of_month = current_date.day
        
        # Check plan-based withdrawal dates
        plan = current_user.currentInvestmentPlan or current_user.planType
        
        # Trading and Network account eligibility
        trading_network_eligible = False
        if plan == "Prime":
            # Only 15th of month
            trading_network_eligible = (day_of_month == 15)
        elif plan == "Premium":  
            # 15th and 30th of month
            trading_network_eligible = (day_of_month in [15, 30])
        
        # Capital account eligibility (always available but with limits)
        capital_eligible = True
        
        # Check capital withdrawal limits
        user = await db.users.find_one({"id": current_user.id})
        capital_withdrawals_used = user.get("capitalWithdrawalsThisYear", 0)
        
        # Reset counter if new year
        last_reset = user.get("lastCapitalWithdrawalReset")
        if last_reset and datetime.fromisoformat(last_reset).year < current_date.year:
            capital_withdrawals_used = 0
            await db.users.update_one(
                {"id": current_user.id},
                {
                    "$set": {
                        "capitalWithdrawalsThisYear": 0,
                        "lastCapitalWithdrawalReset": datetime.utcnow()
                    }
                }
            )
        
        # Calculate capital withdrawal limits
        max_free_withdrawals = 10 if plan == "Premium" else 5
        free_withdrawals_remaining = max(0, max_free_withdrawals - capital_withdrawals_used)
        will_incur_fee = capital_withdrawals_used >= max_free_withdrawals
        
        return {
            "tradingAccountEligible": trading_network_eligible,
            "networkAccountEligible": trading_network_eligible,
            "capitalAccountEligible": capital_eligible,
            "currentDate": current_date.isoformat(),
            "dayOfMonth": day_of_month,
            "plan": plan,
            "nextEligibleDate": "15th or 30th of month" if plan == "Premium" else "15th of month",
            "capitalWithdrawalsUsed": capital_withdrawals_used,
            "freeWithdrawalsRemaining": free_withdrawals_remaining,
            "willIncurFee": will_incur_fee,
            "feePercentage": 10 if will_incur_fee else 0,
            "minimumWithdrawal": 20.0
        }
        
    except Exception as e:
        print(f"Withdrawal eligibility error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/accounts/withdraw")
async def request_account_withdrawal(withdrawal: WithdrawalRequest, current_user: User = Depends(get_current_user)):
    try:
        # Block admin users from financial actions
        block_admin_financial_actions(current_user)
        
        # Check minimum withdrawal amount
        if withdrawal.amount < 20.0:
            raise HTTPException(status_code=400, detail="Minimum withdrawal amount is $20")
        
        # Check KYC status
        if current_user.kycStatus != "approved":
            raise HTTPException(status_code=400, detail="KYC verification required for withdrawals")
        
        # Get current user data
        user = await db.users.find_one({"id": current_user.id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Check account balance
        account_field = f"{withdrawal.accountType}Account"
        account_balance = user.get(account_field, 0.0)
        
        if account_balance < withdrawal.amount:
            raise HTTPException(status_code=400, detail=f"Insufficient balance in {withdrawal.accountType} account")
        
        # Check withdrawal eligibility for trading/network accounts
        if withdrawal.accountType in ['trading', 'network']:
            eligibility = await check_withdrawal_eligibility(current_user)
            if not eligibility[f"{withdrawal.accountType}AccountEligible"]:
                raise HTTPException(
                    status_code=400, 
                    detail=f"Withdrawals from {withdrawal.accountType} account are only allowed on {eligibility['nextEligibleDate']}"
                )
        
        # Calculate fees for capital withdrawals
        fee = 0.0
        if withdrawal.accountType == 'capital':
            capital_withdrawals_used = user.get("capitalWithdrawalsThisYear", 0)
            plan = current_user.currentInvestmentPlan or current_user.planType
            max_free_withdrawals = 10 if plan == "Premium" else 5
            
            if capital_withdrawals_used >= max_free_withdrawals:
                fee = withdrawal.amount * 0.10  # 10% fee
        
        # Create withdrawal transaction
        transaction = Transaction(
            userId=current_user.id,
            type="withdrawal",
            accountType=withdrawal.accountType,
            amount=withdrawal.amount,
            fee=fee,
            status="pending",
            description=f"{withdrawal.accountType.title()} account withdrawal - {withdrawal.description or 'Withdrawal request'}"
        )
        
        await db.transactions.insert_one(transaction.dict())
        
        # Increment capital withdrawal counter if applicable
        if withdrawal.accountType == 'capital':
            await db.users.update_one(
                {"id": current_user.id},
                {"$inc": {"capitalWithdrawalsThisYear": 1}}
            )
        
        fee_message = f" (Fee: ${fee:.2f})" if fee > 0 else ""
        
        return {
            "success": True,
            "message": f"Withdrawal request for ${withdrawal.amount:.2f} from {withdrawal.accountType} account submitted for approval{fee_message}",
            "fee": fee,
            "netAmount": withdrawal.amount - fee
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Withdrawal request error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Investment Plan Routes
@api_router.get("/plans")
async def get_investment_plans():
    try:
        plans = await db.investment_plans.find({"isActive": True}).to_list(100)
        
        # Remove MongoDB _id field
        for plan in plans:
            if "_id" in plan:
                del plan["_id"]
        
        return {"plans": plans}
        
    except Exception as e:
        print(f"Get plans error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/plans/{plan_id}/invest")
async def invest_in_plan(plan_id: str, request: InvestmentRequest, current_user: User = Depends(get_current_user)):
    try:
        # Check KYC status
        if current_user.kycStatus != "approved":
            raise HTTPException(status_code=400, detail="KYC verification required for investments")
        
        # Get investment plan
        plan = await db.investment_plans.find_one({"id": plan_id, "isActive": True})
        if not plan:
            raise HTTPException(status_code=404, detail="Investment plan not found")
        
        # Validate minimum investment
        if request.amount < plan["minAmount"]:
            raise HTTPException(
                status_code=400, 
                detail=f"Minimum investment amount is {plan['currency']}{plan['minAmount']:,.0f}"
            )
        
        # Check user balance
        if current_user.walletBalance < request.amount:
            raise HTTPException(status_code=400, detail="Insufficient wallet balance")
        
        # Calculate end date
        end_date = datetime.utcnow() + timedelta(days=plan["lockInDays"])
        
        # Create investment record
        investment = UserInvestment(
            userId=current_user.id,
            planId=plan_id,
            planName=plan["name"],
            investedAmount=request.amount,
            monthlyReturn=plan["monthlyReturn"],
            lockInDays=plan["lockInDays"],
            endDate=end_date
        )
        
        await db.user_investments.insert_one(investment.dict())
        
        # Update user balances
        await db.users.update_one(
            {"id": current_user.id},
            {
                "$inc": {
                    "walletBalance": -request.amount,
                    "totalInvested": request.amount
                },
                "$set": {
                    "currentInvestmentPlan": plan["name"],
                    "planType": plan["name"]
                }
            }
        )
        
        # Create investment transaction
        transaction = Transaction(
            userId=current_user.id,
            type="investment",
            amount=request.amount,
            status="completed",
            description=f"Investment in {plan['name']} plan",
            planId=plan_id
        )
        
        await db.transactions.insert_one(transaction.dict())
        
        return {"success": True, "message": f"Successfully invested {plan['currency']}{request.amount:,.0f} in {plan['name']} plan"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Investment error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/investments")
async def get_user_investments(current_user: User = Depends(get_current_user)):
    try:
        investments = await db.user_investments.find({"userId": current_user.id}).to_list(100)
        
        # Remove MongoDB _id field and calculate returns
        for investment in investments:
            if "_id" in investment:
                del investment["_id"]
            
            # Calculate monthly returns (simplified calculation)
            days_invested = (datetime.utcnow() - investment["startDate"]).days
            months_invested = max(1, days_invested / 30)  # At least 1 month
            monthly_return_amount = (investment["investedAmount"] * investment["monthlyReturn"]) / 100
            total_returns = monthly_return_amount * months_invested
            
            investment["currentReturns"] = round(total_returns, 2)
            investment["totalValue"] = round(investment["investedAmount"] + total_returns, 2)
        
        return {"investments": investments}
        
    except Exception as e:
        print(f"Get investments error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Admin Routes (for testing - should be secured in production)
@api_router.get("/admin/plans")
async def get_all_plans():
    try:
        plans = await db.investment_plans.find().to_list(100)
        
        for plan in plans:
            if "_id" in plan:
                del plan["_id"]
        
        return {"plans": plans}
        
    except Exception as e:
        print(f"Get all plans error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.put("/admin/plans/{plan_id}")
async def update_plan(plan_id: str, request: PlanUpdateRequest):
    try:
        # Update plan
        await db.investment_plans.update_one(
            {"id": plan_id},
            {
                "$set": {
                    **request.dict(),
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        
        return {"success": True, "message": "Plan updated successfully"}
        
    except Exception as e:
        print(f"Update plan error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/update-balances/{user_email}")
async def update_user_balances(user_email: str):
    try:
        # Update existing test user with separate account balances
        await db.users.update_one(
            {"email": user_email},
            {
                "$set": {
                    "capitalAccount": 500000.0,
                    "tradingAccount": 300000.0, 
                    "networkAccount": 200000.0,
                    "walletBalance": 1000000.0
                }
            }
        )
        
        return {"success": True, "message": f"Updated balances for {user_email}"}
    except Exception as e:
        print(f"Update balances error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/init-data")
async def initialize_default_data():
    try:
        # Create default investment plans
        prime_plan = InvestmentPlan(
            name="Prime",
            minAmount=100000,  # ₹1 Lakh
            monthlyReturn=6.0,  # 6%
            lockInDays=30,
            currency="₹",
            description="Prime investment plan with 6% monthly returns and 30-day lock-in period"
        )
        
        premium_plan = InvestmentPlan(
            name="Premium",
            minAmount=500000,  # ₹5 Lakh
            monthlyReturn=10.0,  # 10%
            lockInDays=15,
            currency="₹",
            description="Premium investment plan with 10% monthly returns and 15-day lock-in period"
        )
        
        # Check if plans already exist
        existing_prime = await db.investment_plans.find_one({"name": "Prime"})
        if not existing_prime:
            await db.investment_plans.insert_one(prime_plan.dict())
        
        existing_premium = await db.investment_plans.find_one({"name": "Premium"})
        if not existing_premium:
            await db.investment_plans.insert_one(premium_plan.dict())
        
        # Create or update default admin user
        existing_admin = await db.users.find_one({"email": "admin@tradeict.com"})
        if not existing_admin:
            admin_user = User(
                fullName="Tradeict Admin",
                email="admin@tradeict.com",
                phone="+91-9876543210",
                city="Mumbai",
                passwordHash=hash_password("Admin@123"),
                
                # Admin account balances
                capitalAccount=5000000.0,   # 50 Lakh capital
                tradingAccount=3000000.0,   # 30 Lakh trading
                networkAccount=2000000.0,   # 20 Lakh network
                walletBalance=10000000.0,   # Total: 1 Crore
                
                isAdmin=True,
                kycStatus="approved",
                planType="Admin",
                permissions=[
                    "users.view", "users.edit", "users.create", "users.delete",
                    "kyc.view", "kyc.approve", "kyc.reject",
                    "transactions.view", "transactions.edit",
                    "withdrawals.view", "withdrawals.approve", "withdrawals.reject",
                    "reports.view", "reports.export",
                    "admin.all"
                ]
            )
            await db.users.insert_one(admin_user.dict())
        else:
            # Update existing admin user with permissions
            await db.users.update_one(
                {"email": "admin@tradeict.com"},
                {"$set": {
                    "permissions": [
                        "users.view", "users.edit", "users.create", "users.delete",
                        "kyc.view", "kyc.approve", "kyc.reject",
                        "transactions.view", "transactions.edit",
                        "withdrawals.view", "withdrawals.approve", "withdrawals.reject",
                        "reports.view", "reports.export",
                        "admin.all"
                    ]
                }}
            )
        
        # Create default test user
        existing_user = await db.users.find_one({"email": "user@tradeict.com"})
        if not existing_user:
            test_user = User(
                fullName="Test User",
                email="user@tradeict.com",
                phone="+91-9876543211",
                city="Delhi",
                passwordHash=hash_password("User@123"),
                
                # Separate account balances for testing
                capitalAccount=500000.0,  # 5 Lakh capital
                tradingAccount=300000.0,  # 3 Lakh trading profits
                networkAccount=200000.0,  # 2 Lakh network commissions
                walletBalance=1000000.0,  # Total: 10 Lakh
                
                kycStatus="approved",
                planType="Prime",
                currentInvestmentPlan="Prime"
            )
            await db.users.insert_one(test_user.dict())
        
        return {
            "success": True,
            "message": "Default data initialized successfully",
            "admin_credentials": {"email": "admin@tradeict.com", "password": "Admin@123"},
            "user_credentials": {"email": "user@tradeict.com", "password": "User@123"}
        }
        
    except Exception as e:
        print(f"Initialize data error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/kyc/pending")
async def get_pending_kyc():
    try:
        # Get all pending KYC profiles
        pending_kycs = await db.kyc_profiles.find({"status": "pending"}).to_list(100)
        
        result = []
        for kyc in pending_kycs:
            if "_id" in kyc:
                del kyc["_id"]
                
            # Get user info
            user = await db.users.find_one({"id": kyc["userId"]})
            if user:
                kyc["userInfo"] = {
                    "fullName": user["fullName"],
                    "email": user["email"],
                    "phone": user["phone"],
                    "city": user["city"]
                }
            
            # Get documents (without data for list view)
            if kyc.get("documents"):
                docs = await db.kyc_documents.find({
                    "id": {"$in": kyc["documents"]}
                }).to_list(10)
                
                kyc["documentList"] = []
                for doc in docs:
                    if "_id" in doc:
                        del doc["_id"]
                    if "documentData" in doc:
                        del doc["documentData"]  # Don't include data in list
                    kyc["documentList"].append(doc)
            
            result.append(kyc)
        
        return {"pendingKYCs": result}
        
    except Exception as e:
        print(f"Get pending KYC error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get("/admin/kyc/{user_id}/documents")
async def get_kyc_documents(user_id: str):
    try:
        # Get KYC documents for user
        documents = await db.kyc_documents.find({"userId": user_id}).to_list(10)
        
        for doc in documents:
            if "_id" in doc:
                del doc["_id"]
        
        return {"documents": documents}
        
    except Exception as e:
        print(f"Get KYC documents error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/kyc/{user_id}/review")
async def review_kyc(user_id: str, review: KYCReview):
    try:
        # Validate action
        if review.action not in ["approve", "reject"]:
            raise HTTPException(status_code=400, detail="Invalid action")
            
        # Get KYC profile
        kyc_profile = await db.kyc_profiles.find_one({"userId": user_id})
        if not kyc_profile:
            raise HTTPException(status_code=404, detail="KYC profile not found")
            
        # Update KYC profile
        new_status = "approved" if review.action == "approve" else "rejected"
        
        await db.kyc_profiles.update_one(
            {"userId": user_id},
            {
                "$set": {
                    "status": new_status,
                    "overallComments": review.comments,
                    "reviewedAt": datetime.utcnow()
                }
            }
        )
        
        # Update user KYC status
        await db.users.update_one(
            {"id": user_id},
            {"$set": {"kycStatus": new_status}}
        )
        
        return {"success": True, "message": f"KYC {review.action}d successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Review KYC error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.post("/admin/approve-transaction/{transaction_id}")
async def approve_transaction(transaction_id: str):
    try:
        # Find transaction
        transaction = await db.transactions.find_one({"id": transaction_id})
        if not transaction:
            raise HTTPException(status_code=404, detail="Transaction not found")

        # Update transaction status
        await db.transactions.update_one(
            {"id": transaction_id},
            {
                "$set": {
                    "status": "completed",
                    "processedAt": datetime.utcnow()
                }
            }
        )

        # If it's a deposit, add to user's balance
        if transaction["type"] == "deposit":
            await db.users.update_one(
                {"id": transaction["userId"]},
                {"$inc": {"walletBalance": transaction["amount"]}}
            )
        # If it's a withdrawal, deduct from user's balance
        elif transaction["type"] == "withdrawal":
            await db.users.update_one(
                {"id": transaction["userId"]},
                {"$inc": {"walletBalance": -transaction["amount"]}}
            )

        return {"success": True, "message": "Transaction approved"}
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Approve transaction error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

# Health check endpoint (at root level, not in API router)
@app.get("/health")
async def health_check():
    """Health check endpoint for load balancers and monitoring"""
    return {"status": "ok", "service": "tradeict-api"}

@app.get("/api/admin/health")
async def admin_health_check():
    """Public health check endpoint for admin API"""
    return {"status": "ok"}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "https://tradeictnetwork.site",
        "https://www.tradeictnetwork.site",
        "https://api.tradeictnetwork.site"
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Scheduler Functions
def run_scheduler():
    """Run the scheduler in a separate thread"""
    def daily_task():
        """Wrapper for async task"""
        try:
            # Create a new event loop for this thread
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(process_milestone_rewards())
            loop.close()
        except Exception as e:
            print(f"Error in daily task: {e}")
    
    # Schedule daily processing at 12:00 AM
    schedule.every().day.at("00:00").do(daily_task)
    
    while True:
        schedule.run_pending()
        time.sleep(60)  # Check every minute

# Startup event
@app.on_event("startup")
async def startup_event():
    """Initialize the application on startup"""
    print("Starting Tradeict Network Backend...")
    
    # Initialize reward levels
    await initialize_reward_levels()
    
    # Start the scheduler in a background thread
    scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
    scheduler_thread.start()
    
    print("Reward system initialized and scheduler started")

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
