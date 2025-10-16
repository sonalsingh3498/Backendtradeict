#!/usr/bin/env python3
"""
Create superadmin user for Tradeict Network
Email: admin@tradeictnetwork.site
Password: TradeictAdmin#2025
"""

import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import bcrypt
import uuid
from datetime import datetime
import os
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv('/app/backend/.env')

async def create_superadmin():
    """Create superadmin user with all permissions"""
    
    # Connect to MongoDB
    mongo_url = os.environ.get('MONGO_URL')
    db_name = os.environ.get('DB_NAME', 'tradeict')
    
    if not mongo_url:
        print("❌ MONGO_URL not found in environment")
        sys.exit(1)
    
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]
    
    # Superadmin details
    admin_email = "admin@tradeictnetwork.site"
    temp_password = "TradeictAdmin#2025"
    
    # Check if superadmin already exists
    existing_admin = await db.users.find_one({"email": admin_email})
    
    if existing_admin:
        print(f"ℹ️  Superadmin user {admin_email} already exists")
        print(f"   ID: {existing_admin.get('id')}")
        print(f"   Is Admin: {existing_admin.get('isAdmin')}")
        print(f"   Permissions: {len(existing_admin.get('permissions', []))} permissions")
        
        # Update permissions to ensure all are present
        all_permissions = [
            # User Management
            "users.view",
            "users.edit",
            "users.delete",
            "users.create",
            
            # KYC Management
            "kyc.view",
            "kyc.approve",
            "kyc.reject",
            
            # Financial Operations
            "withdrawals.view",
            "withdrawals.approve",
            "withdrawals.reject",
            "deposits.view",
            "deposits.manage",
            
            # Investment Plans
            "plans.view",
            "plans.create",
            "plans.edit",
            "plans.delete",
            
            # MLM Management
            "mlm.view",
            "mlm.configure",
            "mlm.rewards",
            
            # Notifications
            "notifications.view",
            "notifications.send",
            "notifications.delete",
            
            # Admin Management
            "admin.view",
            "admin.create",
            "admin.edit",
            "admin.delete",
            
            # Role Management
            "roles.view",
            "roles.create",
            "roles.edit",
            "roles.delete",
            
            # Audit Logs
            "audit.view",
            
            # System Management
            "system.view",
            "system.manage",
            "system.configure"
        ]
        
        await db.users.update_one(
            {"email": admin_email},
            {
                "$set": {
                    "isAdmin": True,
                    "permissions": all_permissions,
                    "isActive": True,
                    "updatedAt": datetime.utcnow()
                }
            }
        )
        print(f"✅ Updated superadmin permissions ({len(all_permissions)} permissions)")
        
    else:
        # Hash password
        password_hash = bcrypt.hashpw(temp_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
        # All superadmin permissions
        all_permissions = [
            # User Management
            "users.view",
            "users.edit",
            "users.delete",
            "users.create",
            
            # KYC Management
            "kyc.view",
            "kyc.approve",
            "kyc.reject",
            
            # Financial Operations
            "withdrawals.view",
            "withdrawals.approve",
            "withdrawals.reject",
            "deposits.view",
            "deposits.manage",
            
            # Investment Plans
            "plans.view",
            "plans.create",
            "plans.edit",
            "plans.delete",
            
            # MLM Management
            "mlm.view",
            "mlm.configure",
            "mlm.rewards",
            
            # Notifications
            "notifications.view",
            "notifications.send",
            "notifications.delete",
            
            # Admin Management
            "admin.view",
            "admin.create",
            "admin.edit",
            "admin.delete",
            
            # Role Management
            "roles.view",
            "roles.create",
            "roles.edit",
            "roles.delete",
            
            # Audit Logs
            "audit.view",
            
            # System Management
            "system.view",
            "system.manage",
            "system.configure"
        ]
        
        # Create superadmin user
        superadmin = {
            "id": str(uuid.uuid4()),
            "fullName": "System Administrator",
            "email": admin_email,
            "phone": "0000000000",
            "city": "System",
            "passwordHash": password_hash,
            "referralCode": admin_email.split('@')[0],
            "referredBy": None,
            
            # Bank details (not needed for admin)
            "bankName": None,
            "bankBranch": None,
            "bankIFSC": None,
            "bankAccountNumber": None,
            "bankAccountHolderName": None,
            "upiId": None,
            "preferredWithdrawalMethod": "bank",
            
            # Profile
            "profilePicture": None,
            
            # Account balances (admin doesn't trade)
            "capitalAccount": 0.0,
            "tradingAccount": 0.0,
            "networkAccount": 0.0,
            "walletBalance": 0.0,
            "totalEarnings": 0.0,
            "totalInvested": 0.0,
            "totalReturns": 0.0,
            
            # Withdrawal tracking
            "capitalWithdrawalsThisYear": 0,
            "lastCapitalWithdrawalReset": datetime.utcnow(),
            
            # MLM
            "activeReferrals": 0,
            "level": 1,
            "planType": "Admin",
            "currentInvestmentPlan": None,
            "kycStatus": "approved",  # Pre-approve admin KYC
            
            # Admin settings
            "isActive": True,
            "isAdmin": True,
            "permissions": all_permissions,
            "role_ids": [],  # Direct permissions, no role needed
            
            "createdAt": datetime.utcnow(),
            "updatedAt": datetime.utcnow()
        }
        
        # Insert superadmin
        await db.users.insert_one(superadmin)
        
        print("✅ Created superadmin user:")
        print(f"   Email: {admin_email}")
        print(f"   Temporary Password: {temp_password}")
        print(f"   Permissions: {len(all_permissions)} permissions")
        print(f"   User ID: {superadmin['id']}")
        print()
        print("⚠️  IMPORTANT: Change password on first login!")
    
    # Close connection
    client.close()
    
    print()
    print("=" * 60)
    print("Superadmin Account Details")
    print("=" * 60)
    print(f"Email:    {admin_email}")
    print(f"Password: {temp_password}")
    print()
    print("Login at: https://admin.tradeictnetwork.site/login")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(create_superadmin())
