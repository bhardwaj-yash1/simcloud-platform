pipeline {
    agent any

    stages {
        stage('Backend Unit & Regression Tests') {
            steps {
                sh '''
                    python3 -m pip install -r backend/requirements.txt
                    cd backend && pytest -v
                '''
            }
        }

        stage('Build React Operator Console') {
            steps {
                sh 'cd frontend && npm ci && npm run build'
            }
        }

        stage('Build Docker Image') {
            steps {
                sh 'docker build -t simcloud-platform:${BUILD_NUMBER} .'
            }
        }

        stage('Deploy to Kubernetes') {
            steps {
                sh 'bash scripts/deploy.sh'
            }
        }
    }
}
