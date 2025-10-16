#!/usr/bin/env python3
"""
Create test user for Tradeict Network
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

async def create_test_user():
    """Create a test regular user"""
    
    # Connect to MongoDB
    mongo_url = os.environ.get('MONGO_URL')
    db_name = os.environ.get('DB_NAME', 'tradeict')
    
    if not mongo_url:
        print("❌ MONGO_URL not found in environment")
        sys.exit(1)
    
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]
    
    # Test user details
    user_email = "testuser@tradeictnetwork.site"
    user_password = "TestUser#2025"
    
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_email})
    
    if existing_user:
        print(f"ℹ️  Test user {user_email} already exists")
        print(f"   ID: {existing_user.get('id')}")
        print(f"   Is Admin: {existing_user.get('isAdmin', False)}")
        client.close()
        return
    
    # Hash password
    password_hash = bcrypt.hashpw(user_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    # Create test user
    test_user = {
        "id": str(uuid.uuid4()),
        "fullName": "Test User",
        "email": user_email,
        "phone": "9876543210",
        "city": "Test City",
        "passwordHash": password_hash,
        "referralCode": "TESTUSER",
        "referredBy": None,
        
        # Bank details
        "bankName": "Test Bank",
        "bankBranch": "Test Branch",
        "bankIFSC": "TEST0123456",
        "bankAccountNumber": "1234567890",
        "bankAccountHolderName": "Test User",
        "upiId": "testuser@upi",
        "preferredWithdrawalMethod": "bank",
        
        # Profile
        "profilePicture": None,
        
        # Account balances
        "capitalAccount": 1000.0,
        "tradingAccount": 500.0,
        "networkAccount": 250.0,
        "walletBalance": 1750.0,
        "totalEarnings": 100.0,
        "totalInvested": 1000.0,
        "totalReturns": 50.0,
        
        # Withdrawal tracking
        "capitalWithdrawalsThisYear": 0,
        "lastCapitalWithdrawalReset": datetime.utcnow(),
        
        # MLM
        "activeReferrals": 0,
        "level": 1,
        "planType": "Basic",
        "currentInvestmentPlan": None,
        "kycStatus": "pending",
        
        # User settings
        "isActive": True,
        "isAdmin": False,
        "permissions": [],
        "role_ids": [],
        
        "createdAt": datetime.utcnow(),
        "updatedAt": datetime.utcnow()
    }
    
    # Insert test user
    await db.users.insert_one(test_user)
    
    print("✅ Created test user:")
    print(f"   Email: {user_email}")
    print(f"   Password: {user_password}")
    print(f"   User ID: {test_user['id']}")
    print(f"   Capital Account: ₹{test_user['capitalAccount']}")
    print(f"   Trading Account: ₹{test_user['tradingAccount']}")
    print(f"   Network Account: ₹{test_user['networkAccount']}")
    
    # Close connection
    client.close()
    
    print()
    print("=" * 60)
    print("Test User Account Details")
    print("=" * 60)
    print(f"Email:    {user_email}")
    print(f"Password: {user_password}")
    print()
    print("Login at: https://cloudtunnel-app.preview.emergentagent.com")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(create_test_user())
