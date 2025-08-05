#!/bin/bash


cd `dirname $0`

#recommand use conda to activate ocrflux
#source /opt/anaconda3/bin/activate ocrflux


model_start(){
nohup python ocrflux_server.py  >ocrflux_server.log 2>&1 &
}

model_stop(){
  pid=`ps -ef|grep "ocrflux_server"|grep -v grep| awk '{print $2}'`
  if [ ! -z "${pid}" ];
  then
     ps -ef|grep "${pid}"|grep -v grep| awk '{print $2}'|xargs kill -9
  fi
}



parse_para()
{
case "$1" in
start) model_start;;
stop) model_stop;;
*) echo "illage parameter : $1,only support start|stop";;
esac
}

#-------------------------------------------------------------------
# main
#-------------------------------------------------------------------

parse_para $1

